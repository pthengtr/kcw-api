"""Rich menu message actions must match existing LINE command handlers."""

from __future__ import annotations

import json
from pathlib import Path

from src.handlers.companion_entry import is_companion_command
from src.handlers.explorer_entry import is_explorer_command
from src.handlers.receive_notes_entry import is_receive_notes_command
from src.handlers.services_menu import is_services_menu_request
from src.handlers.stock_check_entry import is_stock_check_command
from src.handlers.transfer_entry import is_transfer_command
from src.staff_shell.catalog import get_service

SPEC = Path(__file__).resolve().parents[1] / "scripts" / "line_rich_menu" / "menu_spec.json"

EXPECTED_TEXTS = [
    "ไทเกอร์",
    "เช็คสต็อก",
    "ค้นหา",
    "โอนสินค้า",
    "รับชำระลูกหนี้",
    "บริการทั้งหมด",
]


def test_rich_menu_message_actions_match_handlers():
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    areas = spec["areas"]
    assert len(areas) == 6

    texts = [a["action"]["text"] for a in areas]
    assert texts == EXPECTED_TEXTS
    assert is_companion_command(texts[0])
    assert is_stock_check_command(texts[1])
    assert is_explorer_command(texts[2])
    assert is_transfer_command(texts[3])
    assert is_receive_notes_command(texts[4])
    assert is_services_menu_request(texts[5])
    for area in areas:
        assert area["action"]["type"] == "message"

    # Rich-menu display name is Tiger Pay; service id/label stay companion / ไทเกอร์เพย์.
    assert areas[0]["action"]["label"] == "Tiger Pay"
    companion = get_service("companion")
    assert companion is not None
    assert companion.id == "companion"
    assert companion.label == "ไทเกอร์เพย์"
    # Search tile display name matches catalog / page headers (not "ค้นหา PARTS9").
    assert areas[2]["action"]["label"] == "ค้นหา"
    p9 = get_service("parts9-explorer")
    assert p9 is not None
    assert p9.label == "ค้นหา"


def test_rich_menu_geometry_is_line_full_size_3x2():
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    assert spec["size"] == {"width": 2500, "height": 1686}
    assert spec["chatBarText"] == "เมนู"

    areas = spec["areas"]
    assert [(a["bounds"]["x"], a["bounds"]["y"]) for a in areas] == [
        (0, 240),
        (833, 240),
        (1667, 240),
        (0, 963),
        (833, 963),
        (1667, 963),
    ]
    assert [a["bounds"]["width"] for a in areas] == [833, 834, 833, 833, 834, 833]
    assert [a["bounds"]["height"] for a in areas] == [723, 723, 723, 723, 723, 723]
    # Header (y=0..240) is visual-only; the six cells cover the content area.
    covered = sum(a["bounds"]["width"] * a["bounds"]["height"] for a in areas)
    assert covered == 2500 * (1686 - 240)
