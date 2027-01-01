import os
import re
import time
from urllib.parse import quote

from supabase import create_client, Client

from src.bot.line_bot import download_line_message_content
from src.queries import lookup_product_identity_by_bcode
from src.repos.product_image_events import (
    EVENT_DELETE,
    event_type_for_upload,
    record_product_image_event,
)


def _supabase_api_url() -> str:
    """HTTPS project API URL for storage (not a Postgres DSN).

    Prefer ``SUPABASE_URL``. Older SYP envs sometimes only set ``SUPABASE_DB_URL`` to the
    same https host, or to a postgres:// DSN — skip non-http values so list/upload/delete
    do not fail with ``Invalid URL`` while public photo links still work.
    """
    for key in ("SUPABASE_URL", "SUPABASE_DB_URL"):
        raw = (os.getenv(key) or "").strip().rstrip("/")
        if raw.startswith("http://") or raw.startswith("https://"):
            return raw
    return ""


SUPABASE_URL = _supabase_api_url()
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_IMAGE_BUCKET = os.getenv("SUPABASE_IMAGE_BUCKET", "pictures")
SUPABASE_IMAGE_BASE_FOLDER = os.getenv("SUPABASE_IMAGE_BASE_FOLDER", "product").strip("/")

MAX_PRODUCT_IMAGES = 5
LINE_REPLY_MESSAGE_LIMIT = 5
IMAGE_SESSION_TTL_SECONDS = int(os.getenv("LINE_IMAGE_UPLOAD_SESSION_TTL_SECONDS", "600"))

UPLOAD_SESSIONS: dict[str, dict] = {}
DELETE_SESSIONS: dict[str, dict] = {}

END_SESSION_WORDS = {
    "เสร็จ",
    "จบ",
    "done",
    "ยกเลิก",
    "cancel",
}

supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)

def get_product_image_folder(bcode: str) -> str:
    bcode = normalize_bcode(bcode).strip("/")
    if not bcode:
        return ""

    if SUPABASE_IMAGE_BASE_FOLDER:
        return f"{SUPABASE_IMAGE_BASE_FOLDER}/{bcode}"

    return bcode

def build_public_storage_url(bucket: str, path: str, version: str | None = None) -> str:
    path = path.lstrip("/")
    url = f"{SUPABASE_URL}/storage/v1/object/public/{bucket}/{path}"

    # fixed filenames may be cached; version query helps LINE fetch fresh image
    if version:
        url = f"{url}?v={quote(str(version), safe='')}"

    return url


def normalize_bcode(value: str | None) -> str:
    """Keep the typed code intact, including leading zeros."""
    return (value or "").strip()


def format_product_identity(identity: dict | None) -> str:
    identity = identity or {}
    bcode = normalize_bcode(identity.get("bcode") or identity.get("BCODE"))
    descr = str(identity.get("descr") or identity.get("DESCR") or "").strip() or "-"
    model = str(identity.get("model") or identity.get("MODEL") or "").strip()
    brand = str(identity.get("brand") or identity.get("BRAND") or "").strip()

    lines = [
        f"รหัสสินค้า: {bcode}",
        f"ชื่อสินค้า: {descr}",
    ]
    if model:
        lines.append(f"รุ่น: {model}")
    if brand:
        lines.append(f"ยี่ห้อ: {brand}")
    return "\n".join(lines)


def _identity_from_lookup_row(row: dict, fallback_bcode: str) -> dict:
    return {
        "bcode": normalize_bcode(row.get("BCODE") or fallback_bcode),
        "descr": str(row.get("DESCR") or "").strip(),
        "brand": str(row.get("BRAND") or "").strip(),
        "model": str(row.get("MODEL") or "").strip(),
    }


def _session_identity(session: dict | None) -> dict:
    session = session or {}
    identity = session.get("identity")
    if isinstance(identity, dict) and normalize_bcode(identity.get("bcode")):
        return identity
    return {
        "bcode": normalize_bcode(session.get("bcode")),
        "descr": "",
        "brand": "",
        "model": "",
    }


def _not_found_reply(bcode: str) -> dict:
    return {
        "type": "text",
        "text": f"ไม่พบรหัสสินค้า {bcode} ครับ",
    }


def _lookup_failed_reply(bcode: str) -> dict:
    return {
        "type": "text",
        "text": (
            f"ยังตรวจสอบรหัสสินค้า {bcode} ไม่ได้ครับ\n"
            "กรุณาลองใหม่อีกครั้ง"
        ),
    }


def resolve_product_identity(engine, bcode: str) -> tuple[dict | None, dict | None]:
    """Return (identity, error_reply). Never invent a product from a previous session."""
    requested = normalize_bcode(bcode)
    if not requested:
        return None, None

    try:
        row = lookup_product_identity_by_bcode(engine, requested)
    except Exception as e:
        print("PRODUCT IMAGE LOOKUP ERROR:", e)
        return None, _lookup_failed_reply(requested)

    if not row:
        return None, _not_found_reply(requested)

    identity = _identity_from_lookup_row(row, requested)
    # Exact match only: keep leading zeros and never reuse another product's row.
    if identity["bcode"] != requested:
        return None, _not_found_reply(requested)
    return identity, None


def _text_flex_bubble(text: str) -> dict:
    contents = []
    for line in (text or "").split("\n"):
        contents.append(
            {
                "type": "text",
                "text": line or " ",
                "wrap": True,
                "size": "sm",
            }
        )
    return {
        "type": "bubble",
        "body": {
            "type": "box",
            "layout": "vertical",
            "spacing": "sm",
            "contents": contents or [{"type": "text", "text": " ", "size": "sm"}],
        },
    }


def _image_flex_bubble(url: str, label: str) -> dict:
    return {
        "type": "bubble",
        "hero": {
            "type": "image",
            "url": url,
            "size": "full",
            "aspectRatio": "1:1",
            "aspectMode": "cover",
        },
        "body": {
            "type": "box",
            "layout": "vertical",
            "contents": [
                {
                    "type": "text",
                    "text": label,
                    "size": "sm",
                }
            ],
        },
    }


def _pack_text_and_images(
    header_text: str,
    image_messages: list[dict],
    quick_reply: dict | None = None,
) -> dict:
    """Keep every product photo and stay within LINE's 5-message reply limit."""
    image_messages = list(image_messages or [])[:MAX_PRODUCT_IMAGES]

    if not image_messages:
        message = {"type": "text", "text": header_text}
        if quick_reply:
            message["quickReply"] = quick_reply
        return {"type": "messages", "messages": [message]}

    if 1 + len(image_messages) <= LINE_REPLY_MESSAGE_LIMIT:
        messages = [{"type": "text", "text": header_text}, *image_messages]
        if quick_reply:
            messages[-1]["quickReply"] = quick_reply
        return {"type": "messages", "messages": messages}

    bubbles = [_text_flex_bubble(header_text)]
    for index, image in enumerate(image_messages, start=1):
        url = image.get("originalContentUrl") or image.get("previewImageUrl") or ""
        bubbles.append(_image_flex_bubble(url, f"รูป {index}"))

    flex = {
        "type": "flex",
        "altText": (header_text or "รูปสินค้า").replace("\n", " ")[:400],
        "contents": {
            "type": "carousel",
            "contents": bubbles,
        },
    }
    if quick_reply:
        flex["quickReply"] = quick_reply
    return {"type": "messages", "messages": [flex]}


def expected_product_image_names(bcode: str) -> list[str]:
    bcode = normalize_bcode(bcode)
    return [
        f"{bcode}.jpg",
        f"{bcode}_2.jpg",
        f"{bcode}_3.jpg",
        f"{bcode}_4.jpg",
        f"{bcode}_5.jpg",
    ]


def expected_product_image_paths(bcode: str) -> list[str]:
    folder = get_product_image_folder(bcode)
    return [f"{folder}/{name}" for name in expected_product_image_names(bcode)]


def _now() -> float:
    return time.time()


def _is_expired(session: dict | None) -> bool:
    if not session:
        return True
    return float(session.get("expires_at") or 0) < _now()


def _get_active_session(store: dict[str, dict], line_user_id: str | None) -> dict | None:
    line_user_id = (line_user_id or "").strip()
    if not line_user_id:
        return None

    session = store.get(line_user_id)
    if _is_expired(session):
        store.pop(line_user_id, None)
        return None

    return session


def _clear_session(store: dict[str, dict], line_user_id: str | None):
    line_user_id = (line_user_id or "").strip()
    if line_user_id:
        store.pop(line_user_id, None)


def _display_name_from_access(access: dict | None, line_user_id: str | None = None) -> str:
    access = access or {}
    name = (
        access.get("display_name")
        or access.get("line_display_name")
        or line_user_id
        or ""
    )
    return str(name).strip()


def _extend_session(session: dict):
    session["expires_at"] = _now() + IMAGE_SESSION_TTL_SECONDS


def _item_timestamp(item: dict) -> str:
    return (
        item.get("updated_at")
        or item.get("created_at")
        or item.get("last_modified")
        or ""
    )


def _list_expected_image_items(bcode: str) -> list[dict]:
    bcode = normalize_bcode(bcode)
    if not bcode:
        return []

    folder = get_product_image_folder(bcode)
    expected_names = expected_product_image_names(bcode)
    expected_set = set(expected_names)

    try:
        items = supabase.storage.from_(SUPABASE_IMAGE_BUCKET).list(folder)
    except Exception as e:
        print("SUPABASE IMAGE LIST ERROR:", e)
        return []

    if not items:
        return []

    results = []
    for item in items:
        name = item.get("name", "")
        if name not in expected_set:
            continue

        copied = dict(item)
        copied["path"] = f"{folder}/{name}"
        copied["slot_no"] = expected_names.index(name) + 1
        copied["version"] = _item_timestamp(copied)
        results.append(copied)

    results.sort(key=lambda x: x.get("slot_no", 999))
    return results


def list_product_images(bcode: str, max_images: int = MAX_PRODUCT_IMAGES) -> list[str]:
    items = _list_expected_image_items(bcode)
    return [item["path"] for item in items[:max_images]]


def _list_product_image_messages(bcode: str, max_images: int = MAX_PRODUCT_IMAGES) -> list[dict]:
    items = _list_expected_image_items(bcode)

    messages = []
    for item in items[:max_images]:
        url = build_public_storage_url(
            SUPABASE_IMAGE_BUCKET,
            item["path"],
            version=item.get("version"),
        )
        messages.append(
            {
                "type": "image",
                "originalContentUrl": url,
                "previewImageUrl": url,
            }
        )

    return messages


def is_image_command(text: str) -> bool:
    t = (text or "").strip().lower()

    return (
        t == "img"
        or t.startswith("img ")
        or t == "รูป"
        or t.startswith("รูป ")
        or t == "ภาพ"
        or t.startswith("ภาพ ")
        or t == "เพิ่มรูป"
        or t.startswith("เพิ่มรูป ")
        or t == "ลบรูป"
        or t.startswith("ลบรูป ")
    )


def _is_upload_command(text: str) -> bool:
    t = (text or "").strip().lower()
    return t == "เพิ่มรูป" or t.startswith("เพิ่มรูป ")


def _is_delete_command(text: str) -> bool:
    t = (text or "").strip().lower()
    return t == "ลบรูป" or t.startswith("ลบรูป ")


def _extract_delete_selection(text: str) -> int | None:
    t = (text or "").strip()
    m = re.match(r"^ลบรูป\s+([1-5])$", t)
    if not m:
        return None
    return int(m.group(1))


def extract_image_key(text: str) -> str | None:
    parts = (text or "").strip().split(maxsplit=1)
    if len(parts) < 2:
        return None
    return parts[1].strip()


def _start_upload_session(line_user_id: str, identity: dict):
    _clear_session(DELETE_SESSIONS, line_user_id)
    _clear_session(UPLOAD_SESSIONS, line_user_id)

    bcode = normalize_bcode(identity.get("bcode"))
    UPLOAD_SESSIONS[line_user_id] = {
        "bcode": bcode,
        "identity": dict(identity),
        "expires_at": _now() + IMAGE_SESSION_TTL_SECONDS,
        "uploaded_count": 0,
    }


def _start_delete_session(line_user_id: str, identity: dict, image_paths: list[str]):
    _clear_session(UPLOAD_SESSIONS, line_user_id)
    _clear_session(DELETE_SESSIONS, line_user_id)

    bcode = normalize_bcode(identity.get("bcode"))
    DELETE_SESSIONS[line_user_id] = {
        "bcode": bcode,
        "identity": dict(identity),
        "image_paths": image_paths,
        "expires_at": _now() + IMAGE_SESSION_TTL_SECONDS,
    }


def _clear_image_sessions(line_user_id: str | None):
    _clear_session(UPLOAD_SESSIONS, line_user_id)
    _clear_session(DELETE_SESSIONS, line_user_id)


def _is_new_product_image_command(text: str) -> bool:
    if _extract_delete_selection(text) is not None:
        return False
    if not is_image_command(text):
        return False
    return bool(extract_image_key(text))

def _qr_message(label: str, text: str) -> dict:
    return {
        "type": "action",
        "action": {
            "type": "message",
            "label": label,
            "text": text,
        },
    }


def _qr_camera(label: str = "ถ่ายรูป") -> dict:
    return {
        "type": "action",
        "action": {
            "type": "camera",
            "label": label,
        },
    }


def _qr_camera_roll(label: str = "เลือกรูป") -> dict:
    return {
        "type": "action",
        "action": {
            "type": "cameraRoll",
            "label": label,
        },
    }


def _build_upload_session_quick_reply(bcode: str) -> dict:
    return {
        "items": [
            _qr_camera_roll("เลือกรูป"),
            _qr_camera("ถ่ายรูป"),
            _qr_message("เสร็จ", "เสร็จ"),
        ]
    }


def _build_after_upload_done_quick_reply(bcode: str) -> dict:
    return {
        "items": [
            _qr_message("เช็คสินค้า", f"เช็ค {bcode}"),
            _qr_message("ดูรูป", f"รูป {bcode}"),
            _qr_message("ลบรูป", f"ลบรูป {bcode}"),
            _qr_message("เพิ่มรูป", f"เพิ่มรูป {bcode}"),
        ]
    }


def _build_no_image_quick_reply(bcode: str) -> dict:
    return {
        "items": [
            _qr_message("เช็คสินค้า", f"เช็ค {bcode}"),
            _qr_message("เพิ่มรูป", f"เพิ่มรูป {bcode}"),
        ]
    }


def _build_view_quick_reply(bcode: str) -> dict:
    return {
        "items": [
            {
                "type": "action",
                "action": {
                    "type": "message",
                    "label": "เพิ่มรูป",
                    "text": f"เพิ่มรูป {bcode}",
                },
            },
            {
                "type": "action",
                "action": {
                    "type": "message",
                    "label": "ลบรูป",
                    "text": f"ลบรูป {bcode}",
                },
            },
        ]
    }

def _build_delete_quick_reply(image_count: int) -> dict:
    items = []

    for i in range(1, image_count + 1):
        items.append(
            {
                "type": "action",
                "action": {
                    "type": "message",
                    "label": f"ลบรูป {i}",
                    "text": f"ลบรูป {i}",
                },
            }
        )

    items.append(
        {
            "type": "action",
            "action": {
                "type": "message",
                "label": "เสร็จ",
                "text": "เสร็จ",
            },
        }
    )

    return {"items": items}


def _select_upload_target(bcode: str) -> tuple[str, bool, str | None]:
    bcode = normalize_bcode(bcode)
    folder = get_product_image_folder(bcode)

    existing_items = _list_expected_image_items(bcode)
    existing_names = {item.get("name") for item in existing_items}

    for name in expected_product_image_names(bcode):
        if name not in existing_names:
            return f"{folder}/{name}", False, None

    oldest_item = sorted(
        existing_items,
        key=lambda item: (_item_timestamp(item), item.get("slot_no", 999)),
    )[0]

    return oldest_item["path"], True, oldest_item.get("name")

def _image_messages_from_items(image_items: list[dict]) -> list[dict]:
    messages = []
    for item in image_items[:MAX_PRODUCT_IMAGES]:
        url = build_public_storage_url(
            SUPABASE_IMAGE_BUCKET,
            item["path"],
            version=item.get("version"),
        )
        messages.append(
            {
                "type": "image",
                "originalContentUrl": url,
                "previewImageUrl": url,
            }
        )
    return messages


def _build_delete_preview_response(
    identity: dict,
    image_items: list[dict],
    success_text: str | None = None,
) -> dict:
    """
    Build delete-preview reply.

    Important LINE behavior:
    - Quick reply should be attached to the last message object.
    - If quick reply is attached to an earlier message and the bot sends more
      messages after it, LINE may hide/remove the quick reply.
    """
    identity_text = format_product_identity(identity)
    if not image_items:
        text = success_text or (
            f"สินค้านี้ยังไม่มีรูปครับ\n{identity_text}"
        )
        return {
            "type": "text",
            "text": text,
        }

    header = success_text or (
        "เลือกรูปที่ต้องการลบได้เลยครับ\n"
        f"{identity_text}"
    )
    return _pack_text_and_images(
        header,
        _image_messages_from_items(image_items),
        quick_reply=_build_delete_quick_reply(len(image_items)),
    )

def upload_product_image(bcode: str, image_bytes: bytes, content_type: str | None = None) -> dict:
    bcode = normalize_bcode(bcode)
    if not bcode:
        raise ValueError("Missing bcode")

    if not image_bytes:
        raise ValueError("Empty image content")

    target_path, replaced, replaced_name = _select_upload_target(bcode)

    file_options = {
        "content-type": content_type or "image/jpeg",
        "cache-control": "3600",
        "upsert": "true",
    }

    try:
        supabase.storage.from_(SUPABASE_IMAGE_BUCKET).upload(
            target_path,
            image_bytes,
            file_options=file_options,
        )
    except Exception as e:
        # Fallback for storage clients/environments where upsert is not honored.
        print("SUPABASE IMAGE UPSERT ERROR, TRY REMOVE+UPLOAD:", e)
        try:
            supabase.storage.from_(SUPABASE_IMAGE_BUCKET).remove([target_path])
        except Exception as remove_err:
            print("SUPABASE IMAGE REMOVE BEFORE RETRY ERROR:", remove_err)

        retry_options = {
            "content-type": content_type or "image/jpeg",
            "cache-control": "3600",
        }

        supabase.storage.from_(SUPABASE_IMAGE_BUCKET).upload(
            target_path,
            image_bytes,
            file_options=retry_options,
        )

    return {
        "bcode": bcode,
        "path": target_path,
        "filename": target_path.rsplit("/", 1)[-1],
        "replaced": replaced,
        "replaced_name": replaced_name,
    }


def handle_image_session_text(
    line_user_id: str | None,
    text: str,
    access: dict | None = None,
    engine=None,
) -> dict | None:
    """
    Intercept text while user is inside image upload/delete session.

    Return None if there is no active image session.
    """
    line_user_id = (line_user_id or "").strip()
    t = (text or "").strip()
    t_lower = t.lower()

    delete_session = _get_active_session(DELETE_SESSIONS, line_user_id)
    upload_session = _get_active_session(UPLOAD_SESSIONS, line_user_id)
    if (delete_session or upload_session) and _is_new_product_image_command(t):
        # A new รูป/เพิ่มรูป/ลบรูป [รหัส] must not keep the previous product session.
        _clear_image_sessions(line_user_id)
        return None

    if delete_session:
        identity = _session_identity(delete_session)
        bcode = identity.get("bcode") or delete_session.get("bcode", "")
        identity_text = format_product_identity(identity)

        if t_lower in END_SESSION_WORDS:
            _clear_session(DELETE_SESSIONS, line_user_id)
            return {
                "type": "text",
                "text": (
                    f"จบการลบรูปแล้วครับ\n{identity_text}\nต้องการทำอะไรต่อ?"
                ),
                "quickReply": _build_after_upload_done_quick_reply(bcode),
            }

        selected_no = _extract_delete_selection(t)
        if selected_no is not None:
            image_paths = delete_session.get("image_paths") or []
            index = selected_no - 1

            if index < 0 or index >= len(image_paths):
                return {
                    "type": "text",
                    "text": "ไม่พบรูปตามหมายเลขที่เลือกครับ",
                    "quickReply": _build_delete_quick_reply(len(image_paths)),
                }

            path = image_paths[index]

            verified, lookup_error = resolve_product_identity(engine, bcode)
            if lookup_error:
                if (lookup_error.get("text") or "").startswith("ไม่พบรหัสสินค้า"):
                    _clear_session(DELETE_SESSIONS, line_user_id)
                return lookup_error
            identity = verified or identity
            identity_text = format_product_identity(identity)
            bcode = identity.get("bcode") or bcode

            try:
                supabase.storage.from_(SUPABASE_IMAGE_BUCKET).remove([path])
            except Exception as e:
                print("SUPABASE IMAGE DELETE ERROR:", e)
                return {
                    "type": "text",
                    "text": (
                        f"ลบรูปไม่สำเร็จครับ กรุณาลองใหม่อีกครั้ง\n{identity_text}"
                    ),
                    "quickReply": _build_delete_quick_reply(len(image_paths)),
                }

            record_product_image_event(
                line_user_id=line_user_id,
                display_name=_display_name_from_access(access, line_user_id),
                event_type=EVENT_DELETE,
                bcode=bcode,
                storage_path=path,
                bucket=SUPABASE_IMAGE_BUCKET,
            )

            # Refresh current images after deletion
            refreshed_items = _list_expected_image_items(bcode)
            refreshed_paths = [item["path"] for item in refreshed_items]

            # If no image remains, end delete session
            if not refreshed_paths:
                _clear_session(DELETE_SESSIONS, line_user_id)
                return {
                    "type": "text",
                    "text": (
                        f"ลบรูปที่ {selected_no} แล้วครับ ✅\n"
                        f"{identity_text}\n"
                        "ตอนนี้ไม่เหลือรูปแล้วครับ"
                    ),
                    "quickReply": _build_no_image_quick_reply(bcode),
                }

            # Keep delete session alive so user can continue deleting
            delete_session["bcode"] = bcode
            delete_session["identity"] = dict(identity)
            delete_session["image_paths"] = refreshed_paths
            _extend_session(delete_session)

            success_text = (
                f"ลบรูปที่ {selected_no} แล้วครับ ✅\n"
                f"{identity_text}\n"
                "ต้องการลบรูปไหนต่อ เลือกได้เลยครับ"
            )

            return _build_delete_preview_response(
                identity,
                refreshed_items,
                success_text=success_text,
            )

        return {
            "type": "text",
            "text": (
                f"ตอนนี้อยู่ในโหมดลบรูปครับ\n{identity_text}\n"
                'กรุณาเลือกปุ่ม "ลบรูป 1-5" หรือพิมพ์ "เสร็จ" เพื่อจบ'
            ),
            "quickReply": _build_delete_quick_reply(
                len(delete_session.get("image_paths") or [])
            ),
        }

    if upload_session:
        identity = _session_identity(upload_session)
        bcode = identity.get("bcode") or upload_session.get("bcode", "")
        identity_text = format_product_identity(identity)

        if t_lower in END_SESSION_WORDS:
            _clear_session(UPLOAD_SESSIONS, line_user_id)
            return {
                "type": "text",
                "text": (
                    f"จบการเพิ่มรูปแล้วครับ\n{identity_text}\nต้องการทำอะไรต่อ?"
                ),
                "quickReply": _build_after_upload_done_quick_reply(bcode),
            }

        return {
            "type": "text",
            "text": (
                f"ตอนนี้อยู่ในโหมดเพิ่มรูปครับ\n{identity_text}\n"
                'กรุณาส่งรูปภาพ หรือกด "เสร็จ" เพื่อจบ'
            ),
            "quickReply": _build_upload_session_quick_reply(bcode),
        }

    if _extract_delete_selection(t) is not None:
        return {
            "type": "text",
            "text": "ไม่มีรายการรอลบรูปครับ กรุณาพิมพ์ ลบรูป [รหัสสินค้า] ก่อน",
        }

    return None


def handle_line_image_message(
    line_user_id: str | None,
    message_id: str | None,
    access: dict | None = None,
    engine=None,
) -> dict:
    line_user_id = (line_user_id or "").strip()

    upload_session = _get_active_session(UPLOAD_SESSIONS, line_user_id)
    if not upload_session:
        return {
            "type": "text",
            "text": "ถ้าต้องการเพิ่มรูปสินค้า กรุณาพิมพ์ เพิ่มรูป [รหัสสินค้า] ก่อนครับ",
        }

    identity = _session_identity(upload_session)
    bcode = identity.get("bcode") or upload_session.get("bcode", "")
    if not bcode:
        _clear_session(UPLOAD_SESSIONS, line_user_id)
        return {
            "type": "text",
            "text": "ไม่พบรหัสสินค้าใน session ครับ กรุณาพิมพ์ เพิ่มรูป [รหัสสินค้า] อีกครั้ง",
        }

    verified, lookup_error = resolve_product_identity(engine, bcode)
    if lookup_error:
        if (lookup_error.get("text") or "").startswith("ไม่พบรหัสสินค้า"):
            _clear_session(UPLOAD_SESSIONS, line_user_id)
        else:
            lookup_error = {
                **lookup_error,
                "text": (
                    f"{lookup_error.get('text')}\n"
                    "ยังไม่บันทึกรูปเข้าสินค้านี้ครับ"
                ),
                "quickReply": _build_upload_session_quick_reply(bcode),
            }
        return lookup_error

    identity = verified or identity
    bcode = identity.get("bcode") or bcode
    identity_text = format_product_identity(identity)
    upload_session["bcode"] = bcode
    upload_session["identity"] = dict(identity)

    try:
        image_bytes, content_type = download_line_message_content(message_id or "")
        result = upload_product_image(bcode, image_bytes, content_type=content_type)
    except Exception as e:
        print("LINE IMAGE UPLOAD ERROR:", e)
        return {
            "type": "text",
            "text": (
                f"เพิ่มรูปไม่สำเร็จครับ\n{identity_text}\n"
                'กรุณาส่งรูปใหม่อีกครั้ง หรือกด "เสร็จ" เพื่อจบ'
            ),
            "quickReply": _build_upload_session_quick_reply(bcode),
        }

    record_product_image_event(
        line_user_id=line_user_id,
        display_name=_display_name_from_access(access, line_user_id),
        event_type=event_type_for_upload(replaced=bool(result.get("replaced"))),
        bcode=bcode,
        storage_path=result.get("path"),
        bucket=SUPABASE_IMAGE_BUCKET,
    )

    upload_session["uploaded_count"] = int(upload_session.get("uploaded_count") or 0) + 1
    _extend_session(upload_session)

    if result["replaced"]:
        detail = f"ครบ 5 รูปแล้ว จึงแทนรูปเก่าสุด: {result['replaced_name']}"
    else:
        detail = f"บันทึกเป็นไฟล์: {result['filename']}"

    return {
        "type": "text",
        "text": (
            f"เพิ่มรูปแล้ว ✅\n"
            f"{identity_text}\n"
            f"{detail}\n"
            'ส่งรูปต่อได้เลย หรือกด "เสร็จ" เพื่อจบ'
        ),
        "quickReply": _build_upload_session_quick_reply(bcode),
    }


def handle_start_upload_command(
    text: str,
    line_user_id: str | None,
    engine=None,
) -> dict:
    requested = normalize_bcode(extract_image_key(text))
    if not requested:
        return {
            "type": "text",
            "text": "กรุณาระบุรหัสสินค้า เช่น เพิ่มรูป 22010585",
        }

    line_user_id = (line_user_id or "").strip()
    if not line_user_id:
        return {
            "type": "text",
            "text": "ไม่พบ LINE user id จึงเริ่มโหมดเพิ่มรูปไม่ได้ครับ",
        }

    identity, lookup_error = resolve_product_identity(engine, requested)
    if lookup_error:
        return lookup_error

    bcode = identity["bcode"]
    _start_upload_session(line_user_id, identity)

    return {
        "type": "text",
        "text": (
            "พร้อมเพิ่มรูปสินค้าแล้วครับ\n"
            f"{format_product_identity(identity)}\n"
            "ส่งได้หลายรูป ระบบจะอัปโหลดทันทีทีละรูป\n"
            'กดเลือกรูป / ถ่ายรูป หรือกด "เสร็จ" เพื่อจบ'
        ),
        "quickReply": _build_upload_session_quick_reply(bcode),
    }


def handle_delete_image_command(
    text: str,
    line_user_id: str | None,
    engine=None,
) -> dict:
    requested = normalize_bcode(extract_image_key(text))
    if not requested:
        return {
            "type": "text",
            "text": "กรุณาระบุรหัสสินค้า เช่น ลบรูป 22010585",
        }

    line_user_id = (line_user_id or "").strip()
    if not line_user_id:
        return {
            "type": "text",
            "text": "ไม่พบ LINE user id จึงเริ่มโหมดลบรูปไม่ได้ครับ",
        }

    identity, lookup_error = resolve_product_identity(engine, requested)
    if lookup_error:
        return lookup_error

    bcode = identity["bcode"]
    image_items = _list_expected_image_items(bcode)
    image_paths = [item["path"] for item in image_items]

    if not image_paths:
        return {
            "type": "text",
            "text": (
                "สินค้านี้ยังไม่มีรูปครับ\n"
                f"{format_product_identity(identity)}"
            ),
            "quickReply": _build_no_image_quick_reply(bcode),
        }

    _start_delete_session(line_user_id, identity, image_paths)

    return _build_delete_preview_response(identity, image_items)

def handle_view_image_command(text: str, engine=None) -> dict:
    requested = normalize_bcode(extract_image_key(text))
    if not requested:
        return {
            "type": "text",
            "text": "กรุณาระบุรหัสสินค้า เช่น รูป 22010585",
        }

    identity, lookup_error = resolve_product_identity(engine, requested)
    if lookup_error:
        return lookup_error

    bcode = identity["bcode"]
    identity_text = format_product_identity(identity)
    image_messages = _list_product_image_messages(bcode, max_images=MAX_PRODUCT_IMAGES)

    # Existing product with no photos: keep เพิ่มรูป, and show the real name.
    if not image_messages:
        return {
            "type": "messages",
            "messages": [
                {
                    "type": "text",
                    "text": (
                        "สินค้านี้ยังไม่มีรูปครับ\n"
                        f"{identity_text}"
                    ),
                    "quickReply": _build_view_quick_reply(bcode),
                }
            ],
        }

    header = (
        f"รูปสินค้า {len(image_messages)} รูป\n"
        f"{identity_text}"
    )
    return _pack_text_and_images(
        header,
        image_messages,
        quick_reply=_build_view_quick_reply(bcode),
    )

def handle_image_command(
    text: str,
    line_user_id: str | None = None,
    engine=None,
) -> dict:
    if _is_upload_command(text):
        return handle_start_upload_command(
            text,
            line_user_id=line_user_id,
            engine=engine,
        )

    selected_no = _extract_delete_selection(text)
    if selected_no is not None:
        return {
            "type": "text",
            "text": "ไม่มีรายการรอลบรูปครับ กรุณาพิมพ์ ลบรูป [รหัสสินค้า] ก่อน",
        }

    if _is_delete_command(text):
        return handle_delete_image_command(
            text,
            line_user_id=line_user_id,
            engine=engine,
        )

    return handle_view_image_command(text, engine=engine)
