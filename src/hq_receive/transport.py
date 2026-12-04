"""Service 1 — Transport inbound rounds (standalone, HQ).

No vendor/PO matching, no KSS write, no goods-entry queue.
Each round = multi-photo evidence (bill + boxes/goods) with receiver /
branch / timestamp captured from the authed operator.

Flow: the operator enters box count and attaches photos on the device, then
saves once. A round (``round_id``, kept for future Service 2 linkage) exists
only after the save succeeded with >= 1 photo. ``client_token`` makes the save
idempotent: retrying the same draft never creates a second round.
"""
from __future__ import annotations

import uuid
from typing import Any

from src.hq_receive import db_v2
from src.hq_receive import storage
from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError

MAX_PHOTOS = 100
MAX_PHOTO_BYTES = 15 * 1024 * 1024
_ID_NS = uuid.UUID("6f1c2d5e-4a3b-4c7d-9e8f-0a1b2c3d4e5f")
_EXT = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/heic": ".heic"}

# (bytes, content_type, filename)
PhotoInput = tuple[bytes, str, str]


def _branch() -> str:
    return str(getattr(get_hq_receive_settings(), "hq_receive_branch", "HQ") or "HQ")


def _parse_boxes(value: Any) -> int:
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        raise HqReceiveError("invalid_box_count", "กรุณากรอกจำนวนกล่อง") from None
    if n < 1 or n > 9999:
        raise HqReceiveError("invalid_box_count", "จำนวนกล่องต้องเป็นตัวเลขตั้งแต่ 1 ขึ้นไป")
    return n


def round_id_for_token(client_token: str) -> str:
    token = (client_token or "").strip()
    if not (8 <= len(token) <= 80):
        raise HqReceiveError("invalid_token", "ไม่พบรหัสรายการรับของ กรุณารีเฟรชหน้าแล้วลองใหม่")
    return str(uuid.uuid5(_ID_NS, token))


def _clean_photos(photos: list[PhotoInput]) -> list[tuple[bytes, str]]:
    out: list[tuple[bytes, str]] = []
    for raw, ctype, _name in photos:
        if not raw:
            continue
        ctype = (ctype or "image/jpeg").lower().split(";")[0].strip() or "image/jpeg"
        if not ctype.startswith("image/"):
            raise HqReceiveError("invalid_image", "ไฟล์ที่แนบต้องเป็นรูปภาพ")
        if len(raw) > MAX_PHOTO_BYTES:
            raise HqReceiveError("image_too_large", "รูปมีขนาดใหญ่เกินไป (สูงสุด 15 MB ต่อรูป)")
        out.append((raw, ctype))
    return out


def _upload(round_id: str, raw: bytes, ctype: str, prefix: str) -> dict[str, Any]:
    sha = storage.sha256_hex(raw)
    name = f"{prefix}_{sha[:12]}{_EXT.get(ctype, '.jpg')}"
    path = storage.proof_path("transport", round_id, filename=name)
    stored = storage.upload_bytes(path, raw, content_type=ctype)
    return {
        "round_id": round_id,
        "storage_path": stored,
        "mime": ctype,
        "sha256": sha,
        "size_bytes": len(raw),
    }


def _with_urls(rnd: dict[str, Any]) -> dict[str, Any]:
    for ph in rnd.get("photos") or []:
        sp = ph.get("storage_path")
        if sp:
            ph["url"] = storage.signed_url(sp)
    rnd["photo_count"] = len(rnd.get("photos") or [])
    return rnd


def receive_round(*, actor: str, actor_id: str = "", client_token: str, box_count: Any, note: str = "",
                  photos: list[PhotoInput]) -> dict[str, Any]:
    """Create a round together with its photos. Idempotent per ``client_token``."""
    round_id = round_id_for_token(client_token)
    boxes = _parse_boxes(box_count)
    files = _clean_photos(photos)
    if not files:
        raise HqReceiveError("photo_required", "ต้องมีรูปอย่างน้อย 1 รูปจึงจะบันทึกรับของได้")
    if len(files) > MAX_PHOTOS:
        raise HqReceiveError("too_many_photos", f"แนบรูปได้ไม่เกิน {MAX_PHOTOS} รูป")

    existing = db_v2.find_transport_round(round_id)
    if existing and existing.get("photos"):
        # Already saved (double tap / retry after a lost response): do not duplicate.
        out = _with_urls(existing)
        out["duplicate"] = True
        return out

    uploaded: list[dict[str, Any]] = []
    created_here = False
    try:
        for i, (raw, ctype) in enumerate(files, start=1):
            uploaded.append(_upload(round_id, raw, ctype, f"{i:02d}"))
        if not existing:
            try:
                db_v2.insert_transport_round_strict({
                    "round_id": round_id,
                    "branch": _branch(),
                    "box_count": boxes,
                    "note": (note or "").strip() or None,
                    "received_by": (actor or "").strip()[:80],
                    "received_by_id": (actor_id or "").strip()[:80],
                    "status": "received",
                })
                created_here = True
            except HqReceiveError:
                # Lost a race with a concurrent identical save?
                again = db_v2.find_transport_round(round_id)
                if again:
                    out = _with_urls(again)
                    out["duplicate"] = True
                    return out
                raise
        db_v2.insert_transport_photos_strict(uploaded)
        db_v2.add_transport_event_strict(
            round_id, action="create", actor=actor, actor_id=actor_id,
            changes={"box_count": boxes, "note": (note or "").strip() or None, "photos": len(uploaded)},
        )
    except Exception:
        if created_here:
            db_v2.delete_transport_round_strict(round_id)
        storage.delete_paths([u["storage_path"] for u in uploaded])
        raise
    out = _with_urls(db_v2.get_transport_round(round_id))
    out["duplicate"] = False
    return out


def _editable(round_id: str) -> dict[str, Any]:
    rnd = db_v2.find_transport_round(round_id)
    if not rnd:
        raise HqReceiveError("not_found", "ไม่พบรอบรับของ")
    if rnd.get("status") == "cancelled":
        raise HqReceiveError("round_cancelled", "รอบนี้ถูกยกเลิกแล้ว แก้ไขไม่ได้")
    return rnd


def update_round(round_id: str, *, actor: str, actor_id: str = "", changes: dict[str, Any]) -> dict[str, Any]:
    """Edit box_count / note. Only keys present in ``changes`` are touched; history is recorded."""
    rnd = _editable(round_id)
    new: dict[str, Any] = {}
    if "box_count" in changes:
        new["box_count"] = _parse_boxes(changes.get("box_count"))
    if "note" in changes:
        new["note"] = str(changes.get("note") or "").strip() or None
    diff = {k: {"from": rnd.get(k), "to": v} for k, v in new.items() if rnd.get(k) != v}
    if not diff:
        return _with_urls(rnd)
    ev = db_v2.add_transport_event_strict(round_id, action="edit", actor=actor, actor_id=actor_id, changes=diff)
    try:
        db_v2.update_transport_round_strict(round_id, {k: v for k, v in new.items() if k in diff})
    except Exception:
        db_v2.delete_transport_event(str(ev.get("event_id") or ""))
        raise
    return _with_urls(db_v2.get_transport_round(round_id))


def cancel_round(round_id: str, *, actor: str, actor_id: str = "", reason: str = "") -> dict[str, Any]:
    _editable(round_id)
    reason = (reason or "").strip()[:300]
    ev = db_v2.add_transport_event_strict(round_id, action="cancel", actor=actor, actor_id=actor_id,
                                          changes={"reason": reason or None})
    try:
        db_v2.update_transport_round_strict(round_id, {
            "status": "cancelled",
            "cancelled_at": db_v2._now(),
            "cancelled_by": (actor or "")[:80],
            "cancel_reason": reason or None,
        })
    except Exception:
        db_v2.delete_transport_event(str(ev.get("event_id") or ""))
        raise
    return _with_urls(db_v2.get_transport_round(round_id))


def add_photos(round_id: str, *, photos: list[PhotoInput], actor: str = "", actor_id: str = "") -> dict[str, Any]:
    """Attach more photos to a saved round (history recorded)."""
    rnd = _editable(round_id)
    files = _clean_photos(photos)
    if not files:
        raise HqReceiveError("photo_required", "ไม่มีรูปที่จะเพิ่ม")
    have = {p.get("sha256") for p in rnd.get("photos") or []}
    # Retried batches re-send photos that are already attached; only count the new ones.
    fresh = {storage.sha256_hex(raw) for raw, _ctype in files} - have
    if len(rnd.get("photos") or []) + len(fresh) > MAX_PHOTOS:
        raise HqReceiveError("too_many_photos", f"แนบรูปได้ไม่เกิน {MAX_PHOTOS} รูป")
    uploaded: list[dict[str, Any]] = []
    try:
        for raw, ctype in files:
            if storage.sha256_hex(raw) in have:
                continue  # same image already attached (retry)
            uploaded.append(_upload(round_id, raw, ctype, "add"))
        if uploaded:
            db_v2.insert_transport_photos_strict(uploaded)
            db_v2.add_transport_event_strict(round_id, action="add_photos", actor=actor, actor_id=actor_id,
                                             changes={"photos_added": len(uploaded)})
    except Exception:
        storage.delete_paths([u["storage_path"] for u in uploaded])
        raise
    return _with_urls(db_v2.get_transport_round(round_id))


def add_photo(round_id: str, *, image_bytes: bytes, content_type: str = "image/jpeg",
              filename: str = "01.jpg", actor: str = "", actor_id: str = "") -> dict[str, Any]:
    """Single-photo variant kept for API compatibility."""
    return add_photos(round_id, photos=[(image_bytes, content_type, filename)], actor=actor, actor_id=actor_id)


def list_rounds(*, search: str = "", limit: int = 50) -> dict[str, Any]:
    rounds = db_v2.list_transport_rounds(search=search, limit=limit)
    return {"rounds": rounds, "count": len(rounds)}


def recent_senders(*, limit: int = 50) -> dict[str, Any]:
    """Distinct sender names (stored in ``note``) previously entered, most recent first."""
    seen: set[str] = set()
    senders: list[str] = []
    for r in db_v2.list_transport_rounds(limit=500):
        name = str(r.get("note") or "").strip()
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        senders.append(name)
        if len(senders) >= limit:
            break
    return {"senders": senders}


def get_round(round_id: str) -> dict[str, Any]:
    return _with_urls(db_v2.get_transport_round(round_id))
