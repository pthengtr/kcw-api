from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from src.tiger_pay import external_transfer_service as svc
from src.tiger_pay.cash_inventory import build_daily_report
from src.tiger_pay.external_transfer_service import (
    ExternalTransferError,
    cancel_external_transfer,
    confirm_external_transfer,
    record_external_transfer,
)
from src.tiger_pay.payment_service import PaymentServiceError, send_payment_for_bill
from tests.test_tiger_pay_companion import MOCK_OPEN_BILL

JPEG = b"\xff\xd8\xff\xe0fakejpeg"


def _row(**over):
    base = {
        "id": "xfer0001",
        "pos_bill_id": "bill-1001",
        "pos_bill_number": "B2607140001",
        "bill_amount": 250.0,
        "slip_amount": 250.0,
        "amount_match": True,
        "amount_diff": 0.0,
        "ai_status": "ok",
        "ai_warnings": [],
        "slip_path": "public/tiger_pay/external_transfer/2026-12-02/xfer0001.jpg",
        "status": "recorded",
    }
    base.update(over)
    return base


def _ok_verification(**over):
    base = {
        "ai_status": "ok",
        "slip_amount": 250.0,
        "amount_match": True,
        "amount_diff": 0.0,
        "confidence": "high",
        "transfer_date": "2026-12-02",
        "reference": "REF123",
        "warnings": [],
    }
    base.update(over)
    return base


def _patches(verification, *, existing=None, duplicate=None, create_row=None):
    created = create_row or _row()
    return (
        patch("src.tiger_pay.external_transfer_service.get_open_bill", return_value=MOCK_OPEN_BILL),
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.get_recorded_external_transfer_for_bill", return_value=existing),
        patch("src.tiger_pay.external_transfer_service.repos.get_successful_attempt_for_bill", return_value=None),
        patch("src.tiger_pay.external_transfer_service.repos.get_active_attempt_for_bill", return_value=None),
        patch("src.tiger_pay.external_transfer_service.cloud_qr_repos.get_blocking_cloud_qr_for_bill", return_value=None),
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.find_by_slip_sha256", return_value=duplicate),
        patch("src.tiger_pay.external_transfer_service._verify_slip", return_value=verification),
        patch("src.tiger_pay.external_transfer_service._upload_slip", return_value=created["slip_path"]),
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.create_external_transfer", return_value=created),
    )


def _record(verification, **kw):
    ps = _patches(verification, **kw)
    for p in ps:
        p.start()
    try:
        return record_external_transfer(
            MagicMock(),
            "bill-1001",
            image_bytes=JPEG,
            content_type="image/jpeg",
            note="  ลูกค้าโอน  ",
            submitted_by="U1",
            submitted_by_name="Ops",
        ), ps[-1]
    finally:
        for p in ps:
            p.stop()


def test_record_match_is_not_flagged():
    result, _ = _record(_ok_verification())
    assert result["verification"]["amount_match"] is True
    assert result["external_transfer"]["flagged"] is False
    assert result["external_transfer"]["slip_url"]


def test_record_mismatch_is_saved_and_flagged():
    verification = _ok_verification(
        slip_amount=200.0,
        amount_match=False,
        amount_diff=-50.0,
        warnings=["ยอดสลิป 200.00 ไม่ตรงกับยอดบิล 250.00"],
    )
    result, _ = _record(
        verification,
        create_row=_row(slip_amount=200.0, amount_match=False, amount_diff=-50.0),
    )
    assert result["external_transfer"]["flagged"] is True
    assert result["verification"]["amount_match"] is False


def test_record_ai_unavailable_still_saves_flagged():
    verification = _ok_verification(
        ai_status="unavailable", slip_amount=None, amount_match=False, amount_diff=None
    )
    result, _ = _record(
        verification,
        create_row=_row(ai_status="unavailable", slip_amount=None, amount_match=False),
    )
    assert result["external_transfer"]["flagged"] is True


def test_record_passes_clean_note_and_submitter_to_repo():
    ps = _patches(_ok_verification())
    for p in ps:
        p.start()
    try:
        record_external_transfer(
            MagicMock(), "bill-1001", image_bytes=JPEG, content_type="image/jpeg",
            note="  ลูกค้าโอน  ", submitted_by="U1", submitted_by_name="Ops",
        )
        create = svc.external_transfer_repos.create_external_transfer
        kwargs = create.call_args.kwargs
        assert kwargs["note"] == "ลูกค้าโอน"
        assert kwargs["submitted_by"] == "U1"
        assert kwargs["slip_sha256"] and len(kwargs["slip_sha256"]) == 64
        assert float(kwargs["bill_amount"]) == 250.0
    finally:
        for p in ps:
            p.stop()


def test_record_duplicate_slip_warning_reaches_repo():
    ps = _patches(_ok_verification(), duplicate=_row(id="old", pos_bill_number="B0000"))
    for p in ps:
        p.start()
    try:
        record_external_transfer(
            MagicMock(), "bill-1001", image_bytes=JPEG, content_type="image/jpeg"
        )
        warnings = svc.external_transfer_repos.create_external_transfer.call_args.kwargs["ai_warnings"]
        assert any("B0000" in w for w in warnings)
    finally:
        for p in ps:
            p.stop()


@pytest.mark.parametrize(
    "content_type,data,code",
    [
        ("application/pdf", JPEG, "invalid_image"),
        ("image/jpeg", b"", "invalid_image"),
        ("image/jpeg", b"x" * (svc.MAX_SLIP_BYTES + 1), "invalid_image"),
    ],
)
def test_record_rejects_bad_images(content_type, data, code):
    with pytest.raises(ExternalTransferError) as exc:
        record_external_transfer(
            MagicMock(), "bill-1001", image_bytes=data, content_type=content_type
        )
    assert exc.value.code == code


def test_record_blocks_bill_with_existing_transfer():
    ps = _patches(_ok_verification(), existing=_row())
    for p in ps:
        p.start()
    try:
        with pytest.raises(ExternalTransferError) as exc:
            record_external_transfer(
                MagicMock(), "bill-1001", image_bytes=JPEG, content_type="image/jpeg"
            )
        assert exc.value.code == "payment_already_completed"
    finally:
        for p in ps:
            p.stop()


def test_record_blocks_cn_payout_bill():
    payout = MOCK_OPEN_BILL.__class__(**{**MOCK_OPEN_BILL.__dict__, "kind": "payout"})
    with patch("src.tiger_pay.external_transfer_service.get_open_bill", return_value=payout):
        with pytest.raises(ExternalTransferError) as exc:
            record_external_transfer(
                MagicMock(), "bill-1001", image_bytes=JPEG, content_type="image/jpeg"
            )
    assert exc.value.code == "not_collect_bill"


def test_record_bill_not_found():
    with patch("src.tiger_pay.external_transfer_service.get_open_bill", return_value=None):
        with pytest.raises(ExternalTransferError) as exc:
            record_external_transfer(
                MagicMock(), "nope", image_bytes=JPEG, content_type="image/jpeg"
            )
    assert exc.value.code == "bill_not_found"


def test_verify_slip_unavailable_when_ai_disabled():
    settings = MagicMock(ai_available=False)
    with patch("src.pay_notes.config.get_pay_notes_settings", return_value=settings):
        out = svc._verify_slip(JPEG, "image/jpeg", expected_amount=250.0)
    assert out["ai_status"] == "unavailable"
    assert out["amount_match"] is False


def test_verify_slip_mismatch_and_unreadable_and_exception():
    settings = MagicMock(ai_available=True, pay_notes_ai_model="m", pay_notes_ai_timeout_seconds=5)
    with (
        patch("src.pay_notes.config.get_pay_notes_settings", return_value=settings),
        patch("src.pay_notes.ai_vision.verify_payment_from_image") as verify,
    ):
        verify.return_value = {
            "extracted_amount": 200.0, "expected_amount": 250.0,
            "difference": -50.0, "match": False, "confidence": "high",
            "transfer_date": "2026-12-02", "reference": "R1", "warnings": [],
        }
        out = svc._verify_slip(JPEG, "image/jpeg", expected_amount=250.0)
        assert out["ai_status"] == "ok" and out["amount_match"] is False
        assert out["slip_amount"] == 200.0
        assert any("ไม่ตรง" in w for w in out["warnings"])

        verify.return_value = {"extracted_amount": 0, "warnings": [], "match": False}
        assert svc._verify_slip(JPEG, "image/jpeg", expected_amount=250.0)["ai_status"] == "unreadable"

        verify.side_effect = RuntimeError("boom")
        assert svc._verify_slip(JPEG, "image/jpeg", expected_amount=250.0)["ai_status"] == "unavailable"


def test_cancel_requires_reason_and_handles_states():
    with pytest.raises(ExternalTransferError) as exc:
        cancel_external_transfer(MagicMock(), "x", reason="  ")
    assert exc.value.code == "reason_required"

    with patch("src.tiger_pay.external_transfer_service.external_transfer_repos.get_external_transfer", return_value=None):
        with pytest.raises(ExternalTransferError) as exc:
            cancel_external_transfer(MagicMock(), "x", reason="wrong bill")
    assert exc.value.code == "not_found"

    with (
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.get_external_transfer", return_value=_row()),
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.cancel_external_transfer_row", return_value=None),
    ):
        with pytest.raises(ExternalTransferError) as exc:
            cancel_external_transfer(MagicMock(), "x", reason="wrong bill")
    assert exc.value.code == "already_cancelled"

    with (
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.get_external_transfer", return_value=_row()),
        patch(
            "src.tiger_pay.external_transfer_service.external_transfer_repos.cancel_external_transfer_row",
            return_value=_row(status="cancelled", cancel_reason="wrong bill"),
        ) as cancel,
    ):
        out = cancel_external_transfer(MagicMock(), "x", reason=" wrong bill ", submitted_by="U1", submitted_by_name="Ops")
    assert out["external_transfer"]["status"] == "cancelled"
    assert cancel.call_args.kwargs["reason"] == "wrong bill"


def test_confirm_requires_note_and_keeps_original_payment_fields():
    flagged = _row(
        ai_status="unreadable",
        slip_amount=None,
        amount_match=False,
        note="ลูกค้าโอนแล้วแต่ไม่มีสลิป",
        bill_amount=17790.0,
        pos_bill_number="3K68-0000045",
    )
    with pytest.raises(ExternalTransferError) as exc:
        confirm_external_transfer(MagicMock(), "xfer0001", note="  ")
    assert exc.value.code == "note_required"

    confirmed = {
        **flagged,
        "admin_confirmed_at": "2026-12-17T13:00:00+00:00",
        "admin_confirmed_by": "Uadmin",
        "admin_confirmed_by_name": "Admin",
        "admin_confirm_note": "เช็คยอดเข้าบัญชีแล้ว",
    }
    with (
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.get_external_transfer", return_value=flagged),
        patch(
            "src.tiger_pay.external_transfer_service.external_transfer_repos.confirm_external_transfer_row",
            return_value=confirmed,
        ) as confirm_row,
        patch("src.tiger_pay.external_transfer_service.external_transfer_repos.create_external_transfer") as create,
    ):
        out = confirm_external_transfer(
            MagicMock(),
            "xfer0001",
            note="  เช็คยอดเข้าบัญชีแล้ว  ",
            submitted_by="Uadmin",
            submitted_by_name="Admin",
        )
    assert create.call_count == 0
    assert confirm_row.call_args.kwargs["note"] == "เช็คยอดเข้าบัญชีแล้ว"
    row = out["external_transfer"]
    assert row["flagged"] is False
    assert row["admin_confirmed"] is True
    assert row["ai_status"] == "unreadable"
    assert row["bill_amount"] == 17790.0
    assert row["slip_path"] == flagged["slip_path"]
    assert row["note"] == flagged["note"]


def test_confirm_rejects_cancelled_already_confirmed_and_unflagged():
    with patch(
        "src.tiger_pay.external_transfer_service.external_transfer_repos.get_external_transfer",
        return_value=_row(status="cancelled"),
    ):
        with pytest.raises(ExternalTransferError) as exc:
            confirm_external_transfer(MagicMock(), "x", note="ok")
    assert exc.value.code == "already_cancelled"

    with patch(
        "src.tiger_pay.external_transfer_service.external_transfer_repos.get_external_transfer",
        return_value=_row(ai_status="unreadable", amount_match=False, admin_confirmed_at="2026-12-17T13:00:00+00:00"),
    ):
        with pytest.raises(ExternalTransferError) as exc:
            confirm_external_transfer(MagicMock(), "x", note="ok")
    assert exc.value.code == "already_confirmed"

    with patch(
        "src.tiger_pay.external_transfer_service.external_transfer_repos.get_external_transfer",
        return_value=_row(),
    ):
        with pytest.raises(ExternalTransferError) as exc:
            confirm_external_transfer(MagicMock(), "x", note="ok")
    assert exc.value.code == "not_flagged"


def test_cash_send_blocked_when_external_transfer_recorded():
    open_api = MagicMock()
    open_api.get_current.return_value = None
    with (
        patch("src.tiger_pay.payment_service.get_open_bill", return_value=MOCK_OPEN_BILL),
        patch("src.tiger_pay.payment_service.repos.get_successful_attempt_for_bill", return_value=None),
        patch("src.tiger_pay.payment_service.cloud_qr_repos.get_successful_cloud_qr_for_bill", return_value=None),
        patch("src.tiger_pay.payment_service.external_transfer_repos.has_recorded_external_transfer", return_value=True),
    ):
        with pytest.raises(PaymentServiceError) as exc:
            send_payment_for_bill(MagicMock(), "bill-1001", payment_type="cash", open_api=open_api)
    assert exc.value.code == "payment_already_completed"


def test_cloud_qr_blocked_when_external_transfer_recorded():
    from src.tiger_pay.cloud_qr_service import CloudQrServiceError, send_cloud_qr_for_bill

    with (
        patch("src.tiger_pay.cloud_qr_service.get_open_bill", return_value=MOCK_OPEN_BILL),
        patch("src.tiger_pay.cloud_qr_service.repos.get_successful_attempt_for_bill", return_value=None),
        patch("src.tiger_pay.cloud_qr_service.external_transfer_repos.has_recorded_external_transfer", return_value=True),
    ):
        with pytest.raises(CloudQrServiceError) as exc:
            send_cloud_qr_for_bill(MagicMock(), "bill-1001")
    assert exc.value.code == "payment_already_completed"


def test_bill_list_attaches_external_transfer():
    from src.tiger_pay.payment_service import list_bills_with_payment_status

    with (
        patch("src.tiger_pay.payment_service.schedule_refresh_active_vouchers"),
        patch("src.tiger_pay.payment_service.list_open_bills", return_value=[MOCK_OPEN_BILL]),
        patch("src.tiger_pay.payment_service.list_cn_bills", return_value=[]),
        patch("src.tiger_pay.payment_service.repos.list_latest_attempts_by_bill_ids", return_value={}),
        patch("src.tiger_pay.payment_service.cloud_qr_repos.list_latest_cloud_qr_by_bill_ids", return_value={}),
        patch("src.tiger_pay.payment_service.voucher_repos.list_latest_vouchers_by_bill_ids", return_value={}),
        patch(
            "src.tiger_pay.payment_service.external_transfer_repos.list_latest_by_bill_ids",
            return_value={"bill-1001": _row(slip_amount=100.0, amount_match=False)},
        ),
        patch("src.tiger_pay.payment_service._orphan_voucher_bill_rows", return_value=[]),
    ):
        rows = list_bills_with_payment_status(MagicMock(), mode="latest", limit="10")
    assert rows[0]["payment_type"] == "external_transfer"
    assert rows[0]["tiger_payment_status"] == "recorded"
    assert rows[0]["payment_attempt_id"] == "xfer0001"
    assert rows[0]["payment_attempt_active"] is False
    assert rows[0]["external_transfer"]["flagged"] is True


def test_build_daily_report_includes_external_transfers_without_touching_hopper():
    txns = [
        {
            "payment_no": "PA1", "payment_type": "cash", "status": "success",
            "amount": "100.00", "total_pay": "100.00", "change_amount": "0.00",
            "payload": {"payment": {"cashList": [{"value": 100, "amount": 1}]}},
        }
    ]
    base = build_daily_report(txns, vouchers=[], opening_items=[], closing_items=[{"type": "Banknote", "value": 100, "amount": 1}])
    report = build_daily_report(
        txns,
        vouchers=[],
        opening_items=[],
        closing_items=[{"type": "Banknote", "value": 100, "amount": 1}],
        external_transfers=[
            {"status": "recorded", "bill_amount": 250.0, "amount_match": True, "ai_status": "ok"},
            {"status": "recorded", "bill_amount": 40.5, "amount_match": False, "ai_status": "ok"},
            {"status": "recorded", "bill_amount": 17790.0, "amount_match": False, "ai_status": "unreadable"},
            {
                "status": "recorded",
                "bill_amount": 10.0,
                "amount_match": False,
                "ai_status": "unreadable",
                "admin_confirmed_at": "2026-12-17T13:00:00+00:00",
            },
            {"status": "cancelled", "bill_amount": 999.0, "amount_match": True, "ai_status": "ok"},
        ],
    )
    assert base["external_transfer_count"] == 0
    assert report["external_transfer_in"] == 18090.5
    assert report["external_transfer_count"] == 4
    assert report["external_transfer_flagged_count"] == 2
    assert report["billed"] == base["billed"] + 18090.5
    assert report["cash_in"] == base["cash_in"]
    assert report["variance"] == base["variance"]
    assert report["qr_promptpay_in"] == base["qr_promptpay_in"]


def test_router_record_search_cancel():
    client = TestClient(app)
    with patch("app.routers.companion.record_external_transfer", return_value={"external_transfer": _row()}) as rec:
        res = client.post(
            "/companion/bills/bill-1001/external-transfer",
            files={"file": ("slip.jpg", JPEG, "image/jpeg")},
            data={"note": "hi"},
        )
    assert res.status_code == 200
    assert rec.call_args.kwargs["image_bytes"] == JPEG
    assert rec.call_args.kwargs["note"] == "hi"

    err = ExternalTransferError("bad", code="invalid_image")
    with patch("app.routers.companion.record_external_transfer", side_effect=err):
        res = client.post(
            "/companion/bills/bill-1001/external-transfer",
            files={"file": ("slip.pdf", b"x", "application/pdf")},
        )
    assert res.status_code == 400

    err = ExternalTransferError("dup", code="payment_already_completed")
    with patch("app.routers.companion.record_external_transfer", side_effect=err):
        res = client.post(
            "/companion/bills/bill-1001/external-transfer",
            files={"file": ("slip.jpg", JPEG, "image/jpeg")},
        )
    assert res.status_code == 409

    with patch(
        "app.routers.companion.search_external_transfers",
        return_value={"items": [], "total": 0, "page": 1, "page_size": 50},
    ) as search:
        res = client.get("/companion/external-transfers?q=B26&from=2026-12-01&to=2026-12-02&flagged=true")
    assert res.status_code == 200
    kw = search.call_args.kwargs
    assert kw["query"] == "B26"
    assert kw["from_day"] == date(2026, 12, 1)
    assert kw["to_day"] == date(2026, 12, 2)
    assert kw["flagged_only"] is True

    assert client.get("/companion/external-transfers?from=bad").status_code == 400

    with patch("app.routers.companion.cancel_external_transfer", return_value={"external_transfer": _row(status="cancelled")}) as cancel:
        res = client.post("/companion/external-transfers/xfer0001/cancel", json={"reason": "wrong"})
    assert res.status_code == 200
    assert cancel.call_args.kwargs["reason"] == "wrong"

    with patch("app.routers.companion.can_force_complete", return_value=False):
        res = client.post("/companion/external-transfers/xfer0001/confirm", json={"note": "checked"})
    assert res.status_code == 403

    confirmed = _row(
        ai_status="unreadable",
        amount_match=False,
        admin_confirmed_at="2026-12-17T13:00:00+00:00",
        admin_confirm_note="checked",
        flagged=False,
        admin_confirmed=True,
    )
    with (
        patch("app.routers.companion.can_force_complete", return_value=True),
        patch("app.routers.companion.confirm_external_transfer", return_value={"external_transfer": confirmed}) as confirm,
    ):
        res = client.post("/companion/external-transfers/xfer0001/confirm", json={"note": "checked"})
    assert res.status_code == 200
    assert confirm.call_args.kwargs["note"] == "checked"

    err = ExternalTransferError("need note", code="note_required")
    with (
        patch("app.routers.companion.can_force_complete", return_value=True),
        patch("app.routers.companion.confirm_external_transfer", side_effect=err),
    ):
        res = client.post("/companion/external-transfers/xfer0001/confirm", json={"note": ""})
    assert res.status_code == 400

    err = ExternalTransferError("nf", code="not_found")
    with patch("app.routers.companion.get_external_transfer_detail", side_effect=err):
        assert client.get("/companion/external-transfers/zzz").status_code == 404


def test_companion_ui_has_transfer_category():
    client = TestClient(app)
    html = client.get("/companion").text
    assert 'data-process="transfer"' in html
    assert 'id="transferDialog"' in html
    assert "transferEligibleTender" in html
    assert "ยืนยันยอดโอน" in html
    assert "แอดมินตรวจสอบแล้ว" in html
    assert 'id="transferConfirmNote"' in html
