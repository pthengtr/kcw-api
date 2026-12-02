"""Service 1 — Transport inbound rounds (standalone, HQ).

No vendor/PO matching, no KSS write, no goods-entry queue.
Each round = multi-photo evidence (bill + boxes/goods) with receiver /
branch / timestamp captured from the authed operator.
"""
from __future__ import annotations

from typing import Any

from src.hq_receive import db_v2
from src.hq_receive import storage
from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError


def create_round(*, actor: str, actor_id: str = "", box_count: int | None = None, note: str = "") -> dict[str, Any]:
    branch = str(getattr(get_hq_receive_settings(), "hq_receive_branch", "HQ") or "HQ")
    return db_v2.create_transport_round({
        "branch": branch,
        "box_count": int(box_count) if box_count is not None else None,
        "note": (note or "").strip() or None,
        "received_by": (actor or "").strip()[:80],
        "received_by_id": (actor_id or "").strip()[:80],
        "status": "open",
    })


def add_photo(round_id: str, *, image_bytes: bytes, content_type: str = "image/jpeg",
              filename: str = "01.jpg", actor: str = "") -> dict[str, Any]:
    rnd = db_v2.get_transport_round(round_id)
    if not rnd:
        raise HqReceiveError("not_found", "ไม่พบรอบรับของ")
    path = storage.proof_path("transport", round_id, filename=filename)
    stored = storage.upload_bytes(path, image_bytes, content_type=content_type)
    photo = db_v2.add_transport_photo({
        "round_id": round_id,
        "storage_path": stored,
        "mime": content_type,
        "sha256": storage.sha256_hex(image_bytes),
        "size_bytes": len(image_bytes),
    })
    photo["url"] = storage.signed_url(stored)
    return photo


def list_rounds(*, search: str = "", limit: int = 50) -> dict[str, Any]:
    rounds = db_v2.list_transport_rounds(search=search, limit=limit)
    return {"rounds": rounds, "count": len(rounds)}


def get_round(round_id: str) -> dict[str, Any]:
    rnd = db_v2.get_transport_round(round_id)
    for ph in rnd.get("photos") or []:
        sp = ph.get("storage_path")
        if sp:
            ph["url"] = storage.signed_url(sp)
    return rnd
