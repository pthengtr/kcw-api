"""Chatbot product search uses the Supabase ICMAS copy; camera scan stays retired."""

from unittest.mock import MagicMock

import pandas as pd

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
        "BCODE": "22010585",
        "DESCR": "น.ม.ฮ. ptt",
        "BRAND": "PTT",
        "MODEL": "18LT Hydraulic HLP68",
        "MCODE": "",
        "PCODE": "",
        "CODE1": "",
        "SIZE1": "",
        "SIZE2": "",
        "SIZE3": "",
        "UI1": "แกลลอน",
        "UI2": "",
        "PRICE1": 130,
        "PRICE2": 120,
        "PRICE3": 110,
        "PRICEM1": 0,
        "COSTNET": 80,
        "qty_hq": 32,
        "qty_syp": 25,
        "location1_hq": "6Y-1-1",
        "location2_hq": "",
        "location1_syp": "",
        "location2_syp": "",
        "updated_at_hq": None,
        "updated_at_syp": None,
        "_ingested_at": None,
    }
    row.update(overrides)
    return row


def _result(rows, *, total=None, offset=0, limit=5):
    df = pd.DataFrame(rows)
    return {
        "items": df,
        "total": len(rows) if total is None else total,
        "bcode_category_prefix": None,
        "limit": limit,
        "offset": offset,
    }


def test_free_text_searches_supabase_copy(monkeypatch):
    calls = []

    def fake_search(engine, query, **kwargs):
        calls.append(query)
        return _result([_hit()])

    monkeypatch.setattr("src.handlers.product.simple_and_search_sql", fake_search)
    reply = route_user_text(MagicMock(), "ลูกปืน 6207", _access(), line_user_id="U1")
    assert reply["type"] == "text"
    assert "เลิกค้นหาสินค้าในแชท" not in reply["text"]
    assert "HQ SQL" not in reply["text"]
    assert "22010585" in reply["text"]
    assert "PTT" in reply["text"]
    assert "สนญ: 32" in reply["text"]
    assert "สาขา: 25" in reply["text"]
    assert "ทุน:" not in reply["text"]
    assert calls == ["ลูกปืน 6207"]


def test_single_bcode_offers_check_quick_reply(monkeypatch):
    monkeypatch.setattr(
        "src.handlers.product.simple_and_search_sql",
        lambda engine, query, **kwargs: _result([_hit()]),
    )
    reply = handle_product_query_response(MagicMock(), "22010585", access=_access())
    assert "รหัสสินค้า: 22010585" in reply["text"]
    assert reply["quickReply"]["items"][0]["action"]["text"] == "เช็ค 22010585"


def test_admin_sees_cost(monkeypatch):
    monkeypatch.setattr(
        "src.handlers.product.simple_and_search_sql",
        lambda engine, query, **kwargs: _result([_hit()]),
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
    assert "15 ลูกปืน" in GREETING_MESSAGE
    assert "parts9 / ค้นหา / สำรวจ" in GREETING_MESSAGE
    assert "ค้นจาก PARTS9 สด" not in GREETING_MESSAGE
    assert "เลิกค้นหาแบบพิมพ์ชื่อ/รหัสในแชทแล้ว" not in GREETING_MESSAGE
    assert "สแกนสินค้า" not in GREETING_MESSAGE


def test_next_page_postback(monkeypatch):
    hits = [_hit(BCODE=f"2201058{i}", DESCR=f"รายการ {i}") for i in range(6)]

    def fake_search(engine, query, limit=5, offset=0, **kwargs):
        page = hits[offset : offset + limit]
        return _result(page, total=6, offset=offset, limit=limit)

    monkeypatch.setattr("src.handlers.product.simple_and_search_sql", fake_search)
    first = handle_product_query_response(MagicMock(), "ลูกปืน", access=_access())
    assert "แสดง 5 รายการแรก" in first["text"]
    data = _encode_next_search_data("ลูกปืน", 5, 5)
    nxt = handle_product_search_next_postback(MagicMock(), data, access=_access())
    assert "รายการ 5" in nxt["text"]
    assert "ถึงรายการสุดท้ายแล้ว" in nxt["text"]
