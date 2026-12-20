from pathlib import Path

from PIL import Image

from src.handlers.services_menu import (
    handle_services_menu,
    is_services_menu_request,
    iter_services_menu_buttons,
)
from src.staff_shell.catalog import line_menu_sections

_ICON_DIR = Path(__file__).resolve().parents[1] / "static" / "line_menu_icons"


def _dominant_stroke_rgb(path: Path) -> tuple[int, int, int]:
    im = Image.open(path).convert("RGBA")
    counts: dict[tuple[int, int, int], int] = {}
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or r + g + b < 40:
                continue
            key = (r, g, b)
            counts[key] = counts.get(key, 0) + 1
    assert counts, f"no stroke pixels in {path.name}"
    return max(counts.items(), key=lambda item: item[1])[0]


def test_line_menu_icons_classic_navy_burgundy():
    """Flex icons follow rich-menu accents: wine for Tiger Pay / AR, navy else."""
    wine = (146, 46, 64)  # #922E40
    navy = (32, 53, 77)  # #20354D
    assert _dominant_stroke_rgb(_ICON_DIR / "pay.png") == wine
    assert _dominant_stroke_rgb(_ICON_DIR / "ar.png") == wine
    for name in (
        "stock",
        "search",
        "transfer",
        "app",
        "hand-coins",
        "file-text",
        "package-plus",
        "clock",
        "truck",
        "shelves",
        "cart",
    ):
        assert _dominant_stroke_rgb(_ICON_DIR / f"{name}.png") == navy


def test_line_menu_icons_are_transparent_outlines():
    """PR #760 baked opaque black pads; LINE then shows heavy squares vs search."""
    for path in sorted(_ICON_DIR.glob("*.png")):
        im = Image.open(path).convert("RGBA")
        px = im.load()
        w, h = im.size
        transparent = 0
        black_opaque = 0
        for y in range(h):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a == 0:
                    transparent += 1
                elif r + g + b < 40:
                    black_opaque += 1
        assert transparent >= 1000, f"{path.name} missing transparent pad"
        assert black_opaque == 0, f"{path.name} still has opaque black background"


def test_menu_not_help():
    assert is_services_menu_request("menu")
    assert is_services_menu_request("เมนู")
    assert is_services_menu_request("บริการทั้งหมด")


def test_menu_has_transfer_button():
    msg = handle_services_menu()
    buttons = iter_services_menu_buttons(msg)
    labels = [c["action"]["label"] for c in buttons]
    texts = [c["action"]["text"] for c in buttons]
    assert "โอนสินค้า" in labels
    assert "โอนสินค้า" in texts
    assert "สถานะใบสั่งซื้อ" not in labels
    assert "สถานะใบสั่งซื้อ" not in texts
    # Online sale and other secondary services remain on the full services card.
    assert "ขายออนไลน์" in labels
    assert "ไทเกอร์เพย์" in labels


def test_menu_is_categorized_two_column():
    msg = handle_services_menu()
    header = msg["contents"]["header"]["contents"]
    assert header[0]["text"] == "KCW SERVICES"
    assert msg["contents"]["header"]["backgroundColor"] == "#20354D"
    body = msg["contents"]["body"]["contents"]
    assert not any(
        c.get("type") == "text" and "กดเลือกบริการ" in (c.get("text") or "")
        for c in body
    )
    titles = [c["text"] for c in body if c.get("type") == "text" and c.get("size") == "xs"]
    assert titles == ["สินค้าและสต็อก", "จัดซื้อ", "ขาย", "การเงิน"]

    # Grid rows: horizontal boxes whose children are tappable service cells.
    grid_rows = [
        c
        for c in body
        if c.get("type") == "box"
        and c.get("layout") == "horizontal"
        and any(
            isinstance(n, dict) and n.get("backgroundColor") == "#FAFAFA"
            for n in (c.get("contents") or [])
        )
    ]
    assert grid_rows, "expected horizontal service rows"
    for row in grid_rows:
        cells = [
            n
            for n in row["contents"]
            if isinstance(n, dict) and n.get("backgroundColor") == "#FAFAFA"
        ]
        assert 1 <= len(cells) <= 2
        assert all(c.get("flex") == 1 for c in cells)
        assert all(c.get("layout") == "baseline" for c in cells)
        assert all(c["action"]["type"] == "message" for c in cells)
        for cell in cells:
            # LINE rejects icon outside baseline boxes — menu would not appear.
            assert cell.get("layout") == "baseline"
            icon = next(n for n in cell["contents"] if n.get("type") == "icon")
            assert icon["size"] == "20px"
            assert ".png?v=" in icon["url"], icon["url"]
            label = next(n for n in cell["contents"] if n.get("type") == "text")
            assert label.get("size") == "sm"
            assert label.get("align") == "start"
            assert label.get("color") == "#28394B"
            assert "gravity" not in label  # invalid inside baseline boxes

    sections = line_menu_sections()
    assert [t for t, _ in sections] == ["สินค้าและสต็อก", "จัดซื้อ", "ขาย", "การเงิน"]
    assert all(services for _title, services in sections)
    # Help is footer-only, not a category grid item.
    assert all(svc.id != "help" for _t, svcs in sections for svc in svcs)
    # Every menu cell still launches the service command directly (no submenu).
    for _title, services in sections:
        for svc in services:
            assert svc.line_command

    help_btns = [
        b for b in iter_services_menu_buttons(msg) if b["action"]["text"] == "help"
    ]
    assert len(help_btns) == 1
    assert help_btns[0]["action"]["label"] == "วิธีใช้งาน"
