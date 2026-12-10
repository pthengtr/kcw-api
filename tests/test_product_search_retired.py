"""Free-text chatbot product search (Supabase ICMAS copy) is retired."""

from unittest.mock import MagicMock

from src.handlers.message import GREETING_MESSAGE
from src.handlers.router import route_user_text


def _access():
    return {"line_user_id": "U1", "is_allowed": True, "access_group": "staff"}


def test_free_text_no_longer_searches_products():
    reply = route_user_text(MagicMock(), "ลูกปืน 6207", _access(), line_user_id="U1")
    assert reply["type"] == "text"
    assert "เลิกค้นหาสินค้าในแชท" in reply["text"]
    assert "ค้นหา" in reply["text"]


def test_scan_command_is_retired():
    reply = route_user_text(MagicMock(), "สแกน", _access(), line_user_id="U1")
    assert reply["type"] == "text"
    assert "เลิกค้นหาสินค้าในแชท" in reply["text"]


def test_help_drops_chat_search_and_scan_sections():
    assert "พิมพ์ชื่อสินค้า" not in GREETING_MESSAGE
    assert "สแกนสินค้า" not in GREETING_MESSAGE
    assert "parts9 / ค้นหา / สำรวจ" in GREETING_MESSAGE
