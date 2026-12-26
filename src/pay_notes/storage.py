from __future__ import annotations

import hashlib
import re
from pathlib import PurePosixPath
from typing import Any

from src.pay_notes.config import get_pay_notes_settings

# Supabase Storage rejects keys with spaces, "+", non-ASCII, etc. (InvalidKey).
_UNSAFE_KEY_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def safe_storage_filename(filename: str | None, *, default: str = "upload.jpg") -> str:
    """Normalize an upload filename into a Supabase-safe object key segment."""
    raw = (filename or "").strip() or default
    raw = raw.replace("\\", "/").rsplit("/", 1)[-1]
    path = PurePosixPath(raw)
    stem = path.stem
    suffix = path.suffix.lower()
    if not re.fullmatch(r"\.[A-Za-z0-9]{1,8}", suffix or ""):
        suffix = PurePosixPath(default).suffix.lower() or ".jpg"
    stem = _UNSAFE_KEY_CHARS.sub("_", stem)
    stem = re.sub(r"_+", "_", stem).strip("._-")
    if not stem:
        stem = PurePosixPath(default).stem or "upload"
    if len(stem) > 80:
        stem = stem[:80].rstrip("._-") or "upload"
    return f"{stem}{suffix}"


def safe_storage_segment(value: str | None, *, default: str = "note") -> str:
    """Normalize acctno/noteno/voucno into a Supabase-safe path segment.

    ASCII-safe values keep identity so existing object keys stay addressable.
    Thai / spaces / other unsafe chars get a stable slug + short hash (avoids
    collisions when different labels sanitize to the same slug).
    """
    raw = (value or "").strip()
    if not raw:
        return default
    raw = raw.replace("\\", "/").replace("/", "_")
    if _SAFE_SEGMENT_RE.fullmatch(raw):
        return raw[:120]
    slug = _UNSAFE_KEY_CHARS.sub("_", raw)
    slug = re.sub(r"_+", "_", slug).strip("._-") or default
    if len(slug) > 40:
        slug = slug[:40].rstrip("._-") or default
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    return f"{slug}_{digest}"


def bill_image_prefix(acctno: str, noteno: str) -> str:
    acct = safe_storage_segment(acctno, default="acct")
    note = safe_storage_segment(noteno, default="note")
    return f"public/pay_note/bill/{acct}/{note}"


PAYMENT_IMAGE_ROOT = "public/pay_note/payment"


def payment_image_prefix(voucno: str) -> str:
    return f"{PAYMENT_IMAGE_ROOT}/{safe_storage_segment(voucno, default='vouc')}"


def public_url(path: str) -> str | None:
    settings = get_pay_notes_settings()
    root = (settings.supabase_url or "").rstrip("/")
    bucket = settings.supabase_image_bucket or "pictures"
    if not root:
        return None
    clean = (path or "").lstrip("/")
    return f"{root}/storage/v1/object/public/{bucket}/{clean}"


def list_folder(client, prefix: str) -> list[dict[str, Any]]:
    settings = get_pay_notes_settings()
    bucket = settings.supabase_image_bucket or "pictures"
    folder = (prefix or "").strip("/")
    try:
        items = client.storage.from_(bucket).list(folder)
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for item in items or []:
        name = (item.get("name") if isinstance(item, dict) else None) or ""
        if not name or name.endswith("/"):
            continue
        rel = f"{folder}/{name}" if folder else name
        url = public_url(rel)
        out.append({"name": name, "path": rel, "url": url})
    return out


def list_payment_proof_prefixes(client, *, batch_size: int = 1000) -> set[str]:
    """Every ``payment_image_prefix`` that holds at least one proof image.

    Listing the parent folder answers "has proof?" for all vouchers at once,
    instead of one Storage call per voucher. Unlike ``list_folder`` this raises
    when Storage fails: an empty set would show every paid voucher as awaiting.
    """
    settings = get_pay_notes_settings()
    bucket = client.storage.from_(settings.supabase_image_bucket or "pictures")
    out: set[str] = set()
    offset = 0
    while True:
        items = bucket.list(
            PAYMENT_IMAGE_ROOT,
            {
                "limit": batch_size,
                "offset": offset,
                "sortBy": {"column": "name", "order": "asc"},
            },
        )
        # Stop on empty, not on a short batch: the server may cap below batch_size.
        if not items:
            return out
        offset += len(items)
        for item in items:
            # Storage reports sub-folders with a null id; loose files are not vouchers.
            if item.get("name") and item.get("id") is None:
                out.add(f"{PAYMENT_IMAGE_ROOT}/{item['name']}")


def upload_bytes(client, path: str, data: bytes, *, content_type: str = "image/jpeg") -> str:
    settings = get_pay_notes_settings()
    bucket = settings.supabase_image_bucket or "pictures"
    clean = (path or "").lstrip("/")
    opts = {"content-type": content_type, "cache-control": "3600", "upsert": "true"}
    try:
        client.storage.from_(bucket).upload(clean, data, file_options=opts)
    except Exception:
        try:
            client.storage.from_(bucket).remove([clean])
        except Exception:
            pass
        client.storage.from_(bucket).upload(
            clean,
            data,
            file_options={"content-type": content_type, "cache-control": "3600"},
        )
    return clean


def remove_paths(client, paths: list[str]) -> list[str]:
    """Delete storage objects. Returns paths that were requested for removal."""
    settings = get_pay_notes_settings()
    bucket = settings.supabase_image_bucket or "pictures"
    clean = [(p or "").lstrip("/") for p in paths if (p or "").strip()]
    if not clean:
        return []
    client.storage.from_(bucket).remove(clean)
    return clean


def relocate_bill_images(client, acctno: str, from_noteno: str, to_noteno: str) -> list[str]:
    """Move bill images when KSS NOTENO gains an auto suffix (_1)."""
    src = from_noteno.strip()
    dst = to_noteno.strip()
    if not src or not dst or src == dst:
        return []
    settings = get_pay_notes_settings()
    bucket = settings.supabase_image_bucket or "pictures"
    src_prefix = bill_image_prefix(acctno, src).strip("/")
    dst_prefix = bill_image_prefix(acctno, dst).strip("/")
    moved: list[str] = []
    for item in list_folder(client, src_prefix):
        name = (item.get("name") or "").strip()
        if not name:
            continue
        src_path = f"{src_prefix}/{name}"
        dst_path = f"{dst_prefix}/{name}"
        try:
            data = client.storage.from_(bucket).download(src_path)
        except Exception:
            continue
        content_type = "application/octet-stream"
        if name.lower().endswith((".jpg", ".jpeg")):
            content_type = "image/jpeg"
        elif name.lower().endswith(".png"):
            content_type = "image/png"
        elif name.lower().endswith(".pdf"):
            content_type = "application/pdf"
        upload_bytes(client, dst_path, data, content_type=content_type)
        try:
            client.storage.from_(bucket).remove([src_path])
        except Exception:
            pass
        moved.append(dst_path)
    return moved
