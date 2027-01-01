"""LINE รูป / เพิ่มรูป / ลบรูป must show the real product and refuse unknown codes."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.handlers.image import (
    DELETE_SESSIONS,
    UPLOAD_SESSIONS,
    expected_product_image_names,
    handle_image_command,
    handle_image_session_text,
    handle_line_image_message,
)
from src.queries import lookup_product_identity_by_bcode


PRODUCT_08054822 = {
    "BCODE": "08054822",
    "DESCR": "ซองถ่านไดชาร์ท",
    "BRAND": "แท้",
    "MODEL": "T/T LN80 MTX",
}
PRODUCT_WITH_PHOTOS = {
    "BCODE": "22010585",
    "DESCR": "น.ม.ฮ. ptt",
    "BRAND": "PTT",
    "MODEL": "18LT Hydraulic HLP68",
}
PRODUCT_NO_PHOTOS = {
    "BCODE": "01050076",
    "DESCR": "BOLT A",
    "BRAND": "",
    "MODEL": "",
}

CATALOG = {
    PRODUCT_08054822["BCODE"]: PRODUCT_08054822,
    PRODUCT_WITH_PHOTOS["BCODE"]: PRODUCT_WITH_PHOTOS,
    PRODUCT_NO_PHOTOS["BCODE"]: PRODUCT_NO_PHOTOS,
}

USER = "U-image-test"
ENGINE = object()


@pytest.fixture(autouse=True)
def _clear_image_sessions():
    UPLOAD_SESSIONS.clear()
    DELETE_SESSIONS.clear()
    yield
    UPLOAD_SESSIONS.clear()
    DELETE_SESSIONS.clear()


def _lookup(_engine, bcode: str):
    return CATALOG.get((bcode or "").strip())


def _image_items(bcode: str, count: int) -> list[dict]:
    names = expected_product_image_names(bcode)
    return [
        {
            "name": names[i],
            "path": f"product/{bcode}/{names[i]}",
            "slot_no": i + 1,
            "version": "v1",
        }
        for i in range(count)
    ]


def _reply_blob(reply: dict) -> str:
    chunks: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in {"text", "altText"} and isinstance(value, str):
                    chunks.append(value)
                elif key in {"originalContentUrl", "previewImageUrl", "url"} and isinstance(value, str):
                    chunks.append(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(reply)
    return "\n".join(chunks)


def _image_urls(reply: dict) -> list[str]:
    urls: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "image" and node.get("originalContentUrl"):
                urls.append(node["originalContentUrl"])
            hero = node.get("hero")
            if isinstance(hero, dict) and hero.get("type") == "image" and hero.get("url"):
                urls.append(hero["url"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(reply)
    # Keep photo order and drop preview duplicates from the same image message.
    seen = set()
    ordered = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def _message_count(reply: dict) -> int:
    if reply.get("type") == "messages":
        return len(reply.get("messages") or [])
    return 1


@pytest.fixture
def catalog_lookup():
    with patch("src.handlers.image.lookup_product_identity_by_bcode", side_effect=_lookup) as mocked:
        yield mocked


def test_lookup_keeps_leading_zeros_and_requires_exact_code():
    captured = {}

    class _Result:
        def mappings(self):
            return self

        def first(self):
            if captured.get("bcode") == "08054822":
                return dict(PRODUCT_08054822)
            return None

    class _Conn:
        def execute(self, _sql, params):
            captured["bcode"] = params["bcode"]
            return _Result()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _Engine:
        def connect(self):
            return _Conn()

    found = lookup_product_identity_by_bcode(_Engine(), "08054822")
    assert found["BCODE"] == "08054822"
    assert found["DESCR"] == "ซองถ่านไดชาร์ท"
    assert captured["bcode"] == "08054822"

    missing = lookup_product_identity_by_bcode(_Engine(), "8054822")
    assert missing is None
    assert captured["bcode"] == "8054822"


def test_view_08054822_shows_name_model_brand_without_stripping_zero(catalog_lookup):
    with patch("src.handlers.image._list_expected_image_items", return_value=[]):
        reply = handle_image_command("รูป 08054822", line_user_id=USER, engine=ENGINE)

    blob = _reply_blob(reply)
    assert "รหัสสินค้า: 08054822" in blob
    assert "ชื่อสินค้า: ซองถ่านไดชาร์ท" in blob
    assert "รุ่น: T/T LN80 MTX" in blob
    assert "ยี่ห้อ: แท้" in blob
    assert "สินค้านี้ยังไม่มีรูปครับ" in blob
    assert "ไม่พบรหัสสินค้า" not in blob
    catalog_lookup.assert_called_with(ENGINE, "08054822")


def test_view_product_with_photos_shows_identity_and_images(catalog_lookup):
    items = _image_items("22010585", 2)
    with patch("src.handlers.image._list_expected_image_items", return_value=items):
        reply = handle_image_command("รูป 22010585", line_user_id=USER, engine=ENGINE)

    blob = _reply_blob(reply)
    assert "ชื่อสินค้า: น.ม.ฮ. ptt" in blob
    assert "รหัสสินค้า: 22010585" in blob
    assert len(_image_urls(reply)) == 2
    assert _message_count(reply) <= 5


def test_unknown_code_is_not_treated_as_missing_photos(catalog_lookup):
    with patch("src.handlers.image._list_expected_image_items", return_value=[]) as listed:
        reply = handle_image_command("รูป 99999999", line_user_id=USER, engine=ENGINE)

    blob = _reply_blob(reply)
    assert blob.strip() == "ไม่พบรหัสสินค้า 99999999 ครับ"
    assert "ยังไม่มีรูป" not in blob
    listed.assert_not_called()
    assert USER not in UPLOAD_SESSIONS


def test_leading_zero_is_not_confused_with_stripped_code(catalog_lookup):
    reply = handle_image_command("รูป 8054822", line_user_id=USER, engine=ENGINE)
    assert "ไม่พบรหัสสินค้า 8054822 ครับ" in _reply_blob(reply)
    catalog_lookup.assert_called_with(ENGINE, "8054822")


def test_five_photos_keep_every_image_and_show_name(catalog_lookup):
    items = _image_items("22010585", 5)
    with patch("src.handlers.image._list_expected_image_items", return_value=items):
        reply = handle_image_command("รูป 22010585", line_user_id=USER, engine=ENGINE)

    blob = _reply_blob(reply)
    urls = _image_urls(reply)
    assert _message_count(reply) <= 5
    assert len(urls) == 5
    assert "ชื่อสินค้า: น.ม.ฮ. ptt" in blob
    for item in items:
        assert item["name"] in blob


def test_start_upload_shows_identity_before_session(catalog_lookup):
    reply = handle_image_command("เพิ่มรูป 08054822", line_user_id=USER, engine=ENGINE)
    blob = _reply_blob(reply)
    assert "พร้อมเพิ่มรูปสินค้าแล้วครับ" in blob
    assert "ชื่อสินค้า: ซองถ่านไดชาร์ท" in blob
    assert UPLOAD_SESSIONS[USER]["bcode"] == "08054822"
    assert UPLOAD_SESSIONS[USER]["identity"]["descr"] == "ซองถ่านไดชาร์ท"


def test_unknown_or_unverified_code_does_not_open_upload_session(catalog_lookup):
    unknown = handle_image_command("เพิ่มรูป 99999999", line_user_id=USER, engine=ENGINE)
    assert "ไม่พบรหัสสินค้า 99999999 ครับ" in _reply_blob(unknown)
    assert USER not in UPLOAD_SESSIONS

    with patch(
        "src.handlers.image.lookup_product_identity_by_bcode",
        side_effect=RuntimeError("db down"),
    ):
        failed = handle_image_command("เพิ่มรูป 08054822", line_user_id=USER, engine=ENGINE)
    assert "ยังตรวจสอบรหัสสินค้า 08054822 ไม่ได้ครับ" in _reply_blob(failed)
    assert USER not in UPLOAD_SESSIONS


def test_upload_success_repeats_code_and_name(catalog_lookup):
    handle_image_command("เพิ่มรูป 08054822", line_user_id=USER, engine=ENGINE)

    with patch("src.handlers.image.download_line_message_content", return_value=(b"img", "image/jpeg")), patch(
        "src.handlers.image.upload_product_image",
        return_value={
            "bcode": "08054822",
            "path": "product/08054822/08054822.jpg",
            "filename": "08054822.jpg",
            "replaced": False,
            "replaced_name": None,
        },
    ) as uploaded, patch("src.handlers.image.record_product_image_event"):
        reply = handle_line_image_message(USER, "mid-1", engine=ENGINE)

    blob = _reply_blob(reply)
    uploaded.assert_called_once()
    assert uploaded.call_args.args[0] == "08054822"
    assert "เพิ่มรูปแล้ว ✅" in blob
    assert "รหัสสินค้า: 08054822" in blob
    assert "ชื่อสินค้า: ซองถ่านไดชาร์ท" in blob


def test_upload_refuses_to_save_when_lookup_fails(catalog_lookup):
    handle_image_command("เพิ่มรูป 08054822", line_user_id=USER, engine=ENGINE)

    with patch(
        "src.handlers.image.lookup_product_identity_by_bcode",
        side_effect=RuntimeError("db down"),
    ), patch("src.handlers.image.upload_product_image") as uploaded, patch(
        "src.handlers.image.download_line_message_content",
        return_value=(b"img", "image/jpeg"),
    ):
        reply = handle_line_image_message(USER, "mid-1", engine=ENGINE)

    uploaded.assert_not_called()
    assert "ยังไม่บันทึกรูปเข้าสินค้านี้ครับ" in _reply_blob(reply)
    assert USER in UPLOAD_SESSIONS


def test_delete_unknown_code_does_not_open_session(catalog_lookup):
    reply = handle_image_command("ลบรูป 99999999", line_user_id=USER, engine=ENGINE)
    assert "ไม่พบรหัสสินค้า 99999999 ครับ" in _reply_blob(reply)
    assert USER not in DELETE_SESSIONS


def test_delete_existing_product_without_photos_is_distinct(catalog_lookup):
    with patch("src.handlers.image._list_expected_image_items", return_value=[]):
        reply = handle_image_command("ลบรูป 01050076", line_user_id=USER, engine=ENGINE)

    blob = _reply_blob(reply)
    assert "สินค้านี้ยังไม่มีรูปครับ" in blob
    assert "ชื่อสินค้า: BOLT A" in blob
    assert "ไม่พบรหัสสินค้า" not in blob
    assert USER not in DELETE_SESSIONS


def test_delete_start_and_success_show_identity(catalog_lookup):
    items = _image_items("22010585", 2)
    with patch("src.handlers.image._list_expected_image_items", return_value=items):
        start = handle_image_command("ลบรูป 22010585", line_user_id=USER, engine=ENGINE)

    start_blob = _reply_blob(start)
    assert "เลือกรูปที่ต้องการลบได้เลยครับ" in start_blob
    assert "ชื่อสินค้า: น.ม.ฮ. ptt" in start_blob
    assert USER in DELETE_SESSIONS

    remaining = items[1:]
    storage = MagicMock()
    with patch("src.handlers.image.supabase") as supabase, patch(
        "src.handlers.image._list_expected_image_items",
        return_value=remaining,
    ), patch("src.handlers.image.record_product_image_event"):
        supabase.storage.from_.return_value = storage
        reply = handle_image_session_text(USER, "ลบรูป 1", engine=ENGINE)

    blob = _reply_blob(reply)
    storage.remove.assert_called_once()
    assert "ลบรูปที่ 1 แล้วครับ ✅" in blob
    assert "รหัสสินค้า: 22010585" in blob
    assert "ชื่อสินค้า: น.ม.ฮ. ptt" in blob


def test_switching_products_does_not_reuse_previous_name_or_session(catalog_lookup):
    handle_image_command("เพิ่มรูป 08054822", line_user_id=USER, engine=ENGINE)
    assert UPLOAD_SESSIONS[USER]["identity"]["descr"] == "ซองถ่านไดชาร์ท"

    intercepted = handle_image_session_text(USER, "เพิ่มรูป 22010585", engine=ENGINE)
    assert intercepted is None
    switched = handle_image_command("เพิ่มรูป 22010585", line_user_id=USER, engine=ENGINE)
    blob = _reply_blob(switched)
    assert "ชื่อสินค้า: น.ม.ฮ. ptt" in blob
    assert "ซองถ่านไดชาร์ท" not in blob
    assert UPLOAD_SESSIONS[USER]["bcode"] == "22010585"
    assert UPLOAD_SESSIONS[USER]["identity"]["descr"] == "น.ม.ฮ. ptt"

    with patch("src.handlers.image.download_line_message_content", return_value=(b"img", "image/jpeg")), patch(
        "src.handlers.image.upload_product_image",
        return_value={
            "bcode": "22010585",
            "path": "product/22010585/22010585.jpg",
            "filename": "22010585.jpg",
            "replaced": False,
            "replaced_name": None,
        },
    ) as uploaded, patch("src.handlers.image.record_product_image_event"):
        saved = handle_line_image_message(USER, "mid-2", engine=ENGINE)

    assert uploaded.call_args.args[0] == "22010585"
    saved_blob = _reply_blob(saved)
    assert "ชื่อสินค้า: น.ม.ฮ. ptt" in saved_blob
    assert "ซองถ่านไดชาร์ท" not in saved_blob
