"""Secure proof storage (private bucket) for HQ receive.

Uses Supabase Storage via the service-role client. The bucket
``hq-receive-proofs`` should be *private* in Supabase (RLS on, no public
URLs); reads go through ``signed_url`` or an authenticated proxy.

Path layout:
  transport/{round_id}/01.jpg
  taxinv/{vendor_acctno}/{tax_inv_no}/01.jpg
  cn/{cn_billno}/01.jpg
  do/{receipt_id}/01.jpg
"""
from __future__ import annotations

import hashlib
import re

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_SAFE = re.compile(r"^[A-Za-z0-9._-]+$")


def safe_segment(value: str | None, *, default: str = "x") -> str:
    raw = (value or "").strip().replace("\\", "/").replace("/", "_")
    if not raw:
        return default
    if _SAFE.fullmatch(raw):
        return raw[:120]
    slug = re.sub(r"_+", "_", _UNSAFE.sub("_", raw)).strip("._-") or default
    return slug[:40] + "_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


def _bucket() -> str:
    settings = get_hq_receive_settings()
    return (getattr(settings, "hq_receive_proof_bucket", "") or "hq-receive-proofs").strip() or "hq-receive-proofs"


def _client():
    from src.hq_receive.db import get_hq_receive_supabase_client

    return get_hq_receive_supabase_client()


def proof_path(kind: str, *segments: str, filename: str = "01.jpg") -> str:
    parts = [safe_segment(kind, default="misc")]
    parts += [safe_segment(s) for s in segments]
    base = "/".join(parts)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", (filename or "01.jpg").strip() or "01.jpg")[:80] or "01.jpg"
    return f"{base}/{safe_name}"


def upload_bytes(path: str, data: bytes, *, content_type: str = "image/jpeg") -> str:
    clean = (path or "").lstrip("/")
    if not clean or not data:
        raise HqReceiveError("empty_image", "ไม่มีไฟล์รูป")
    try:
        client = _client()
        bucket = _bucket()
        client.storage.from_(bucket).upload(clean, data, file_options={"content-type": content_type, "upsert": "true"})
    except HqReceiveError:
        raise
    except Exception as exc:
        raise HqReceiveError("storage_failed", f"เก็บไฟล์หลักฐานไม่สำเร็จ: {exc}") from exc
    return clean


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data or b"").hexdigest()


def signed_url(path: str, expires_in: int = 3600) -> str:
    clean = (path or "").lstrip("/")
    try:
        resp = _client().storage.from_(_bucket()).create_signed_url(clean, expires_in)
        # Supabase python returns dict with signedURL or str.
        if isinstance(resp, dict):
            return str(resp.get("signedURL") or resp.get("signedUrl") or resp.get("url") or "")
        return str(resp or "")
    except Exception:
        return ""


def delete_paths(paths: list[str]) -> list[str]:
    clean = [p.lstrip("/") for p in paths if (p or "").strip()]
    if not clean:
        return []
    try:
        _client().storage.from_(_bucket()).remove(clean)
    except Exception:
        pass
    return clean
