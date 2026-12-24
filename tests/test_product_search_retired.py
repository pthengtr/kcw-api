"""Chatbot product search uses live PARTS9; camera scan stays retired."""

from unittest.mock import MagicMock

from src.handlers.message import GREETING_MESSAGE
from src.handlers.product import (
    _encode_next_search_data,
    handle_product_query_response,
    handle_product_search_next_postback,
)
from src.handlers.router import route_user_text


def _access(group="staff"):
    return {"line_user_id": "U1", "is_allowed": True, "access_group": group}


def _hit(**overrides):
    row = {
        "bcode": "22010585",
        "descr": "ลูกปืน",
        "brand": "KOYO",
        "model": "6207",
        "pcode": "",
        "mcode": "",
        "code1": "I",
        "code1_label": "ลูกปืนตลับ",
        "size_display": "35/72/17",
        "ui1": "ตลับ",
        "ui2": "",
        "prices": {"PRICE1": 130, "PRICE2": 120, "PRICE3": 110},
        "costlast": 80,
        "qtyoh2_hq": 4,
        "qtyoh2_syp": 2,
        "location_hq": "A1",
        "location_syp": "B2",
    }
    row.update(overrides)
    return row


def test_free_text_searches_live_parts9(monkeypatch):
    calls = []

    def fake_search(raw, **kwargs):
        calls.append((raw, kwargs.get("site")))
        if kwargs.get("site") == "hq":
            return [_hit()], None
        return [], None

    monkeypatch.setattr("src.handlers.product.search_products", fake_search)
    reply = route_user_text(MagicMock(), "ลูกปืน 6207", _access(), line_user_id="U1")
    assert reply["type"] == "text"
    assert "เลิกค้นหาสินค้าในแชท" not in reply["text"]
    assert "22010585" in reply["text"]
    assert "ลูกปืน" in reply["text"]
    assert "สนญ: 4" in reply["text"]
    assert "สาขา: 2" in reply["text"]
    assert "ทุน:" not in reply["text"]
    assert calls[0] == ("ลูกปืน 6207", "hq")


def test_exact_bcode_does_not_need_syp_string_search(monkeypatch):
    calls = []

    def fake_search(raw, **kwargs):
        calls.append(kwargs.get("site"))
        return [_hit()], None

    monkeypatch.setattr("src.handlers.product.search_products", fake_search)
    reply = handle_product_query_response(MagicMock(), "22010585", access=_access())
    assert "รหัสสินค้า: 22010585" in reply["text"]
    assert reply["quickReply"]["items"][0]["action"]["text"] == "เช็ค 22010585"
    assert calls == ["hq"]


def test_admin_sees_cost(monkeypatch):
    monkeypatch.setattr(
        "src.handlers.product.search_products",
        lambda raw, **kwargs: ([_hit()], None) if kwargs.get("site") == "hq" else ([], None),
    )
    reply = handle_product_query_response(MagicMock(), "22010585", access=_access("admin"))
    assert "ทุน: 80" in reply["text"]


def test_scan_command_stays_retired():
    reply = route_user_text(MagicMock(), "สแกน", _access(), line_user_id="U1")
    assert reply["type"] == "text"
    assert "สแกนด้วยกล้องในแชทยังไม่เปิดใช้" in reply["text"]
    assert "ค้นหา" in reply["text"]


def test_help_restores_chat_search_and_keeps_parts9_link():
    assert "พิมพ์ชื่อสินค้า" in GREETING_MESSAGE
    assert "22010585" in GREETING_MESSAGE
    assert "parts9 / ค้นหา / สำรวจ" in GREETING_MESSAGE
    assert "เลิกค้นหาแบบพิมพ์ชื่อ/รหัสในแชทแล้ว" not in GREETING_MESSAGE
    assert "สแกนสินค้า" not in GREETING_MESSAGE


def test_next_page_postback(monkeypatch):
    hits = [_hit(bcode=f"2201058{i}", descr=f"รายการ {i}") for i in range(6)]
    monkeypatch.setattr(
        "src.handlers.product.search_products",
        lambda raw, **kwargs: (hits, None) if kwargs.get("site") == "hq" else ([], None),
    )
    first = handle_product_query_response(MagicMock(), "ลูกปืน", access=_access())
    assert "แสดง 5 รายการแรก" in first["text"]
    data = _encode_next_search_data("ลูกปืน", 5, 5)
    nxt = handle_product_search_next_postback(MagicMock(), data, access=_access())
    assert "รายการ 5" in nxt["text"]
    assert "ถึงรายการสุดท้ายแล้ว" in nxt["text"]
