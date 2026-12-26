from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import online_sale as router_mod
from src.online_sale import access, parts9, service
from src.online_sale.errors import OnlineSaleError
from src.online_sale.ui import page
from src.online_sale.writers import cntad_simas
from src.online_sale.writers.cntad_simas import cancel_cntad, cntad_cancel_block

BILL = "CNTAD6912-050"


def _header(**over):
    row = {
        "id": 720757,
        "bill_date": datetime(2026, 12, 26),
        "billtype": "2",
        "acctno": "7LPNT",
        "po": "TAD6912-384",
        "aftertax": -1150.0,
        "canceled": "N",
        "noteno": None,
        "voucno1": None,
        "voucno2": None,
        "paid": "N",
        "cashed": "N",
        "cashamt": 0.0,
        "chkamt": 0.0,
        "posted1": "N",
        "posted2": "N",
        "done": "N",
    }
    row.update(over)
    return row


class FakeParts9:
    """Header, lines, and on-hand for one CNTAD, with transaction rollback."""

    def __init__(self, header=None, lines=None, stock=None):
        self.data = {
            "header": header or _header(),
            "lines": lines
            or [{"id": 1, "jourmode": "1", "bcode": "12054063", "qty": -1.0, "mtp": 1.0}],
            "stock": stock or {"12054063": 10.0},
            "lines_canceled": False,
        }
        self.writes: list[str] = []

    @contextmanager
    def begin(self):
        saved = copy.deepcopy(self.data)
        try:
            yield self
        except Exception:
            self.data = saved
            raise

    def execute(self, sql, params=None):
        statement = str(sql)
        result = MagicMock()
        if "UPDATE dbo." in statement:
            self.writes.append(statement)
            if "dbo.ICMAS" in statement:
                if params["bcode"] in self.data["stock"]:
                    self.data["stock"][params["bcode"]] += params["units"]
            elif "dbo.SIDET" in statement:
                self.data["lines_canceled"] = True
            elif "dbo.SIMAS" in statement:
                assert params == {"id": self.data["header"]["id"]}
                self.data["header"]["canceled"] = "Y"
                result.rowcount = 1
        elif "FROM dbo.SIMAS" in statement:
            assert "UPDLOCK" in statement
            result.mappings.return_value.all.return_value = [dict(self.data["header"])]
        elif "FROM dbo.SIDET" in statement:
            result.mappings.return_value.all.return_value = self.data["lines"]
        return result


@pytest.fixture
def run(monkeypatch):
    low = MagicMock()
    monkeypatch.setattr(cntad_simas, "ensure_hq_low_stock_iclow", low)
    monkeypatch.setattr(
        "src.hq_receive.writers.receive_amend.period_lock_date", lambda: None
    )

    def fetch(conn, bcode):
        if bcode not in conn.data["stock"]:
            return None
        return {"QTYOH2": conn.data["stock"][bcode]}

    monkeypatch.setattr(cntad_simas, "_fetch_icmas_row", fetch)

    def _run(db, record=None):
        monkeypatch.setattr(cntad_simas, "writer_engine_for_branch", lambda branch: db)
        return cancel_cntad(billno=BILL, record=record or MagicMock())

    _run.low = low
    return _run


def test_cancel_reverses_stock_and_only_touches_the_credit_note(run):
    db = FakeParts9()
    record = MagicMock()
    result = run(db, record)
    assert db.data["stock"] == {"12054063": 9.0}
    assert db.data["header"]["canceled"] == "Y"
    assert db.data["lines_canceled"] is True
    assert result["tad_billno"] == "TAD6912-384"
    assert result["stock"] == [{"bcode": "12054063", "before": 10.0, "after": 9.0}]
    record.assert_called_once_with(result)
    assert run.low.call_args.kwargs["qtyoh"] == 9.0
    # Stock, the CN lines, the CN header. Nothing for the TAD or its receipt.
    assert len(db.writes) == 3


def test_cancel_uses_pack_size_and_sums_repeated_products(run):
    line = {"jourmode": "1", "bcode": "A", "mtp": 12.0}
    db = FakeParts9(
        lines=[
            {**line, "id": 1, "qty": -2.0},
            {**line, "id": 2, "qty": -3.0, "mtp": 1.0},
            {**line, "id": 3, "bcode": "B", "qty": -1.0, "mtp": 0.0},
        ],
        stock={"A": 30.0, "B": 0.0},
    )
    run(db)
    assert db.data["stock"] == {"A": 3.0, "B": -1.0}


def test_second_cancel_does_not_move_stock_again(run):
    db = FakeParts9()
    run(db)
    db.writes.clear()
    record = MagicMock()
    with pytest.raises(OnlineSaleError) as exc:
        run(db, record)
    assert exc.value.code == "already_canceled"
    assert exc.value.status == 409
    assert db.data["stock"] == {"12054063": 9.0}
    assert db.writes == []
    record.assert_not_called()


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"noteno": "BN6912-063"}, "noted"),
        ({"paid": "Y"}, "paid"),
        ({"cashed": "Y"}, "paid"),
        ({"voucno1": "RV1"}, "paid"),
        ({"voucno2": "RVI6912-021"}, "paid"),
        ({"cashamt": -100.0}, "paid"),
        ({"chkamt": -100.0}, "paid"),
        ({"posted1": "Y"}, "period_closed"),
        ({"posted2": "Y"}, "period_closed"),
        ({"done": "Y"}, "period_closed"),
    ],
)
def test_cancel_refused_when_billed_paid_or_closed(run, over, code):
    db = FakeParts9(header=_header(**over))
    with pytest.raises(OnlineSaleError) as exc:
        run(db)
    assert exc.value.code == code
    assert db.writes == []


def test_accounting_lock_date_blocks_cancel(monkeypatch):
    monkeypatch.setattr(
        "src.hq_receive.writers.receive_amend.period_lock_date",
        lambda: date(2026, 11, 30),
    )
    assert cntad_cancel_block(_header()) is None
    assert cntad_cancel_block(_header(bill_date=datetime(2026, 11, 30)))[0] == "period_closed"


def test_history_failure_rolls_parts9_back(run):
    db = FakeParts9()
    with pytest.raises(RuntimeError):
        run(db, MagicMock(side_effect=RuntimeError("supabase down")))
    assert db.data["stock"] == {"12054063": 10.0}
    assert db.data["header"]["canceled"] == "N"
    assert db.data["lines_canceled"] is False


def test_missing_product_rolls_back(run):
    db = FakeParts9(stock={"OTHER": 1.0})
    with pytest.raises(OnlineSaleError) as exc:
        run(db)
    assert exc.value.code == "product"
    assert db.data["header"]["canceled"] == "N"


def test_tad_bill_cannot_be_cancelled_here():
    with pytest.raises(OnlineSaleError) as exc:
        cancel_cntad(billno="TAD6912-384", record=MagicMock())
    assert exc.value.code == "bill"


def test_service_requires_reason_and_records_the_person(monkeypatch):
    monkeypatch.setattr(
        service, "get_online_sale_settings", lambda: SimpleNamespace(write_enabled=True)
    )
    monkeypatch.setattr(service, "issuer_label_for_actor", lambda **kw: "นฤมล (ผึ้ง)")
    monkeypatch.setattr(service, "print_cntad_html", MagicMock())
    save = MagicMock()
    monkeypatch.setattr(service, "save_bill_cancellation", save)

    def fake_cancel(*, billno, record):
        result = {"billno": billno, "stock": []}
        record(result)
        return result

    monkeypatch.setattr(service, "cancel_cntad", fake_cancel)
    with pytest.raises(OnlineSaleError) as exc:
        service.cancel_return_payload(BILL, "   ", "peung", line_user_id="U1")
    assert exc.value.code == "reason"
    save.assert_not_called()

    assert service.cancel_return_payload(BILL, " เปิดผิด ", "peung", line_user_id="U1")["ok"]
    assert save.call_args.kwargs == {
        "reason": "เปิดผิด",
        "canceled_by": "นฤมล (ผึ้ง)",
        "line_user_id": "U1",
    }

    save.side_effect = RuntimeError("down")
    with pytest.raises(OnlineSaleError) as exc:
        service.cancel_return_payload(BILL, "เปิดผิด", "peung", line_user_id="U1")
    assert exc.value.code == "history"


@pytest.mark.parametrize(
    ("uid", "group", "allowed"),
    [
        ("U1", "admin", True),
        ("U1", "exec", True),
        ("U1", "staff", False),
        ("U1", None, False),
        ("lan", "admin", False),
        ("tailscale", "admin", False),
        ("", "admin", False),
    ],
)
def test_only_line_admin_or_exec_can_cancel(uid, group, allowed):
    row = {"access_group": group} if group else None
    with patch("src.access.helper.get_line_access", return_value=row), patch(
        "src.db.engine.get_engine"
    ):
        assert access.can_cancel_cntad(uid) is allowed


def test_api_returns_403_without_role(monkeypatch):
    monkeypatch.setattr(
        router_mod,
        "_require_api",
        lambda request: (SimpleNamespace(line_user_id="U1", display_name="x"), None),
    )
    cancel = MagicMock(return_value={"ok": True})
    monkeypatch.setattr(router_mod, "cancel_return_payload", cancel)
    app = FastAPI()
    app.include_router(router_mod.router)
    client = TestClient(app)
    url = f"/online-sale/api/returns/{BILL}/cancel"

    monkeypatch.setattr(router_mod, "can_cancel_cntad", lambda uid: False)
    assert client.post(url, json={"reason": "เปิดผิด"}).status_code == 403
    cancel.assert_not_called()

    monkeypatch.setattr(router_mod, "can_cancel_cntad", lambda uid: True)
    assert client.post(url, json={"reason": "เปิดผิด"}).status_code == 200
    cancel.assert_called_once_with(BILL, "เปิดผิด", "x", line_user_id="U1")


def test_search_rows_say_why_a_cntad_cannot_be_cancelled(monkeypatch):
    monkeypatch.setattr(
        "src.hq_receive.writers.receive_amend.period_lock_date", lambda: None
    )
    base = _header(acctname="LAZADA (PNT TRACTOR)")
    monkeypatch.setattr(
        parts9,
        "_run",
        lambda statement, params: [
            {**base, "billno": "CNTAD6912-050"},
            {**base, "billno": "CNTAD6912-001", "noteno": "BN6912-063"},
            {**base, "billno": "TAD6912-384", "paid": "Y"},
        ],
    )
    blocks = [r["cancel_block"] for r in parts9.search_bills()]
    assert blocks == ["", "วางบิลแล้ว (BN6912-063)", ""]


def test_page_shows_cancel_only_with_permission():
    assert "const CAN_CANCEL_CN = false;" in page(write_enabled=True)
    html = page(write_enabled=True, can_cancel_cn=True)
    assert "const CAN_CANCEL_CN = true;" in html
    assert "data-cancel-cn" in html
