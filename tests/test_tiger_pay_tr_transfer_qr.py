from contextlib import ExitStack
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from src.companion.bills import PosBill
from src.companion.config import CompanionBillSettings
from src.companion.mssql_bills import list_mssql_tr_transfer_bills
from src.companion.sales_source import SalesLine
from src.tiger_pay import external_transfer_repos
from src.tiger_pay import external_transfer_service as ext
from src.tiger_pay import tr_transfer_qr_service as svc
from src.tiger_pay.cash_inventory import build_daily_report
from src.tiger_pay.external_transfer_service import ExternalTransferError
from src.tiger_pay.kshop_qr import build_kshop_payload, render_kshop_card
from src.tiger_pay.reconciliation import reconcile

HEAD = (
    "00020101021130810016A00000067701011201150107536000315010214KB000002091234"
    "0320KPS004KB00000209123431690016A00000067701011301030040214KB000002091234"
    "0420KPS004KB0000020912345303764"
)
JPEG = b"\xff\xd8\xff\xe0fakejpeg"
BILL = PosBill(
    id="721186",
    bill_number="TR7001-005",
    amount=Decimal("1234.56"),
    created_at=datetime(2027, 1, 2, tzinfo=timezone.utc),
    cash_amt=Decimal("0"),
    chk_amt=Decimal("1234.56"),
)
SVC = "src.tiger_pay.tr_transfer_qr_service"
EXT = "src.tiger_pay.external_transfer_service"


def _qr(**over):
    row = {
        "id": "qr1",
        "pos_bill_id": BILL.id,
        "pos_bill_number": BILL.bill_number,
        "amount": 1234.56,
        "qr_payload": build_kshop_payload("1234.56"),
        "status": "pending",
    }
    row.update(over)
    return row


@pytest.fixture
def free_bill():
    with ExitStack() as stack:
        mocks = {}
        for name, target in {
            "recorded": "external_transfer_repos.get_recorded_external_transfer_for_bill",
            "paid": "repos.get_successful_attempt_for_bill",
            "active": "repos.get_active_attempt_for_bill",
            "cloud": "cloud_qr_repos.get_blocking_cloud_qr_for_bill",
            "dup": "external_transfer_repos.find_by_slip_sha256",
        }.items():
            mocks[name] = stack.enter_context(patch(f"{EXT}.{target}", return_value=None))
        stack.enter_context(patch(f"{EXT}.get_open_bill", return_value=BILL))
        mocks["bill"] = stack.enter_context(patch(f"{SVC}.get_open_bill", return_value=BILL))
        mocks["pending"] = stack.enter_context(
            patch(f"{SVC}.tr_transfer_qr_repos.get_pending_tr_qr_for_bill", return_value=None)
        )
        mocks["create"] = stack.enter_context(
            patch(
                f"{SVC}.tr_transfer_qr_repos.create_tr_qr",
                side_effect=lambda engine, qr_id, **kw: {**kw, "id": qr_id, "status": "pending"},
            )
        )
        yield mocks


# Payloads decoded from K SHOP app samples.
@pytest.mark.parametrize(
    "amount,tail",
    [
        ("10", "540510.005802TH630444B0"),
        ("22.22", "540522.225802TH6304F70E"),
        (1234.56, "54071234.565802TH63049A5A"),
    ],
)
def test_payload_matches_kshop_samples(amount, tail):
    assert build_kshop_payload(amount) == HEAD + tail


def test_payload_rejects_bad_input():
    with pytest.raises(ValueError):
        build_kshop_payload(0)
    with pytest.raises(ValueError):
        build_kshop_payload(10, HEAD + "5802TH63040000")


def test_card_is_png():
    png = render_kshop_card(build_kshop_payload(10), bill_number="TR7001-005", amount=10)
    assert png.startswith(b"\x89PNG")


@pytest.mark.parametrize(
    "over,expected",
    [
        ({}, True),
        ({"cash_amt": Decimal("5")}, True),
        ({"bill_number": "3TR7001-005"}, False),
        ({"bill_number": "8K70-0000001"}, False),
        ({"bill_number": "TRX1"}, False),
        ({"chk_amt": Decimal("0"), "cash_amt": Decimal("100")}, False),
        ({"chk_amt": None}, False),
        ({"canceled": True}, False),
    ],
)
def test_eligibility(over, expected):
    assert replace(BILL, **over).is_tr_transfer() is expected


def test_mssql_filters_before_limit():
    settings = CompanionBillSettings(pos_mssql_bills_table="dbo.SIMAS")
    with patch("src.companion.mssql_bills.pd.read_sql", return_value=pd.DataFrame()) as read:
        assert list_mssql_tr_transfer_bills(settings, engine=MagicMock()) == []
    sql = str(read.call_args.args[0])
    assert "[CHKAMT] > 0" in sql and "LIKE 'TR[0-9]%'" in sql


def test_create_uses_chk_amount(free_bill):
    free_bill["bill"].return_value = replace(BILL, chk_amt=Decimal("10"), cash_amt=Decimal("5"))
    out = svc.create_tr_qr(MagicMock(), BILL.id)["tr_qr"]
    assert free_bill["create"].call_args.kwargs["amount"] == Decimal("10.00")
    assert out["status"] == "pending" and "qr_payload" not in out


def test_create_reuses_pending(free_bill):
    free_bill["pending"].return_value = _qr()
    assert svc.create_tr_qr(MagicMock(), BILL.id)["tr_qr"]["id"] == "qr1"
    free_bill["create"].assert_not_called()


def test_create_rejects_ineligible_and_paid(free_bill):
    free_bill["paid"].return_value = {"id": "a"}
    with pytest.raises(ExternalTransferError) as exc:
        svc.create_tr_qr(MagicMock(), BILL.id)
    assert exc.value.code == "payment_already_completed"
    free_bill["bill"].return_value = replace(BILL, chk_amt=Decimal("0"))
    with pytest.raises(ExternalTransferError) as exc:
        svc.create_tr_qr(MagicMock(), BILL.id)
    assert exc.value.code == "tender_not_eligible"


def _evidence(image=JPEG, create=None):
    verification = {
        "ai_status": "ok", "slip_amount": 1200.0, "amount_match": False,
        "amount_diff": -34.56, "confidence": "high", "transfer_date": None,
        "reference": None, "warnings": [],
    }
    with (
        patch(f"{SVC}.tr_transfer_qr_repos.get_tr_qr", return_value=_qr()),
        patch(f"{EXT}.tr_transfer_qr_repos.has_pending_tr_qr", return_value=True),
        patch(f"{EXT}._verify_slip", return_value=verification) as verify,
        patch(f"{EXT}._upload_slip", return_value="p.jpg"),
        patch(
            f"{EXT}.external_transfer_repos.create_external_transfer",
            side_effect=create,
            return_value={"id": "x1", "status": "recorded", "amount_match": False, "category": "tr_qr"},
        ) as made,
    ):
        out = svc.record_tr_qr_evidence(MagicMock(), "qr1", image_bytes=image, content_type="image/jpeg")
    return out, verify, made


def test_evidence_records_tr_qr_transfer(free_bill):
    out, verify, made = _evidence()
    assert verify.call_args.kwargs["expected_amount"] == 1234.56
    assert made.call_args.kwargs["tr_qr_id"] == "qr1"
    assert out["external_transfer"]["flagged"] is True


def test_evidence_requires_image(free_bill):
    with pytest.raises(ExternalTransferError) as exc:
        _evidence(image=b"")
    assert exc.value.code == "invalid_image"


def test_evidence_race_is_conflict(free_bill):
    with pytest.raises(ExternalTransferError) as exc:
        _evidence(create=external_transfer_repos.TrQrNotPending("qr1"))
    assert exc.value.code == "not_active"


def test_repo_does_not_insert_when_qr_closed():
    engine = MagicMock()
    conn = engine.begin.return_value.__enter__.return_value
    conn.execute.return_value.first.return_value = None
    with pytest.raises(external_transfer_repos.TrQrNotPending):
        external_transfer_repos.create_external_transfer(
            engine, transfer_id="x", pos_bill_id="1", pos_bill_number="TR1", bill_amount=1,
            slip_amount=None, amount_match=False, amount_diff=None, ai_status="ok",
            ai_confidence=None, ai_transfer_date=None, ai_reference=None, ai_warnings=[],
            slip_path="p", slip_sha256="s", note=None, submitted_by=None,
            submitted_by_name=None, tr_qr_id="qr1",
        )
    assert conn.execute.call_count == 1


def test_cancel_requires_reason():
    with pytest.raises(ExternalTransferError) as exc:
        svc.cancel_tr_qr(MagicMock(), "qr1", reason=" ")
    assert exc.value.code == "reason_required"


def test_pending_qr_blocks_other_methods(free_bill):
    from src.tiger_pay.cloud_qr_service import CloudQrServiceError, send_cloud_qr_for_bill
    from src.tiger_pay.payment_service import PaymentServiceError, send_payment_for_bill

    api = MagicMock()
    api.get_current.return_value = None
    with (
        patch("src.tiger_pay.tr_transfer_qr_repos.has_pending_tr_qr", return_value=True),
        patch("src.tiger_pay.payment_service.get_open_bill", return_value=BILL),
        patch("src.tiger_pay.cloud_qr_service.get_open_bill", return_value=BILL),
        patch("src.tiger_pay.cloud_qr_repos.get_successful_cloud_qr_for_bill", return_value=None),
    ):
        with pytest.raises(PaymentServiceError) as e1:
            send_payment_for_bill(MagicMock(), BILL.id, payment_type="cash", open_api=api)
        with pytest.raises(CloudQrServiceError) as e2:
            send_cloud_qr_for_bill(MagicMock(), BILL.id)
        with pytest.raises(ExternalTransferError) as e3:
            ext.record_external_transfer(MagicMock(), BILL.id, image_bytes=JPEG, content_type="image/jpeg")
    assert {e1.value.code, e2.value.code, e3.value.code} == {"active_attempt_exists"}


def test_bill_list_shows_pending_qr():
    from src.tiger_pay.payment_service import list_bills_with_payment_status

    ps = "src.tiger_pay.payment_service"
    with (
        patch(f"{ps}.schedule_refresh_active_vouchers"),
        patch("src.companion.bills.list_tr_transfer_bills", return_value=[]),
        patch(f"{ps}.get_open_bill", return_value=BILL),
        patch(f"{ps}.repos.list_latest_attempts_by_bill_ids", return_value={}),
        patch(f"{ps}.cloud_qr_repos.list_latest_cloud_qr_by_bill_ids", return_value={}),
        patch(f"{ps}.voucher_repos.list_latest_vouchers_by_bill_ids", return_value={}),
        patch(f"{ps}.external_transfer_repos.list_latest_by_bill_ids", return_value={}),
        patch(f"{ps}.tr_transfer_qr_repos.list_pending_bill_ids", return_value=[BILL.id]),
        patch(f"{ps}.tr_transfer_qr_repos.list_pending_by_bill_ids", return_value={BILL.id: _qr()}),
    ):
        rows = list_bills_with_payment_status(MagicMock(), tr_transfer_only=True)
    assert rows[0]["payment_type"] == "tr_qr" and rows[0]["payment_attempt_active"]


ROWS = [
    {"status": "recorded", "bill_amount": 100.0, "amount_match": True, "ai_status": "ok"},
    {"status": "recorded", "bill_amount": 50.0, "amount_match": True, "ai_status": "ok", "category": "tr_qr"},
]


def test_daily_report_splits_tr_qr():
    r = build_daily_report([], vouchers=[], opening_items=[], closing_items=[], external_transfers=ROWS)
    assert (r["external_transfer_in"], r["external_transfer_count"]) == (100.0, 1)
    assert (r["tr_qr_in"], r["tr_qr_count"]) == (50.0, 1)
    assert r["billed"] == 150.0 and r["cash_in"] == 0 and r["qr_promptpay_in"] == 0


def test_reconciliation_splits_tr_qr():
    sales = [SalesLine(bill_id=str(i), bill_number=f"TR{i}", amount=Decimal(str(r["bill_amount"]))) for i, r in enumerate(ROWS)]
    r = reconcile(day=date(2027, 1, 2), sales_source="parts9", sales=sales, tiger=[],
                  external={str(i): row for i, row in enumerate(ROWS)})
    a = {ln["key"]: ln["amount"] for ln in r["lines"]}
    assert (a["external_transfer"], a["tr_qr"], a["remaining"]) == (100, 50, 0)


def test_routes():
    client = TestClient(app)
    r = "app.routers.companion"
    with (
        patch(f"{r}.get_engine", return_value=MagicMock()),
        patch(f"{r}._require_companion_user", return_value=None),
        patch(f"{r}.list_bills_with_payment_status", return_value=[]) as lst,
        patch(f"{r}.tr_transfer_qr_service.get_tr_qr_image", return_value=(b"png", "QR-TR1.png")),
        patch(f"{r}.tr_transfer_qr_service.record_tr_qr_evidence", return_value={}) as rec,
    ):
        assert client.get("/companion/tr-qr/bills").status_code == 200
        assert lst.call_args.kwargs["tr_transfer_only"] is True
        img = client.get("/companion/tr-qr/qr1/image.png?download=true")
        assert img.headers["content-disposition"] == 'attachment; filename="QR-TR1.png"'
        assert client.post("/companion/tr-qr/qr1/evidence").status_code == 422
        ok = client.post("/companion/tr-qr/qr1/evidence", files={"file": ("s.jpg", JPEG, "image/jpeg")})
        assert ok.status_code == 200 and rec.call_args.kwargs["image_bytes"] == JPEG
