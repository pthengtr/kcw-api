"""Public read-only stream for stored PO share PDFs (Railway).

Mounted into app.main so the share links are reachable from the public
internet. Only streams bytes already stored by the HQ/SYP boxes; no
PDF generation, no LINE session, no PARTS9, no Chrome on this path.
"""

from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException

from src.hq_po.db import get_hq_po_supabase_client, get_share_link
from src.hq_po.pdf import content_disposition

router = APIRouter(tags=["kcw-share"])


def _serve(token: str):
    settings = get_hq_po_supabase_client  # imported for env consistency
    try:
        client = get_hq_po_supabase_client()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail="supabase not configured") from exc
    row = get_share_link(client, token)
    if not row:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "ลิงก์หมดอายุ กรุณากดเปิด PDF ใหม่"},
        )
    from fastapi.responses import Response

    return Response(
        content=row["pdf"],
        media_type=row.get("content_type") or "application/pdf",
        headers={
            "Content-Disposition": content_disposition(row["filename"]),
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex",
        },
    )


@router.get("/share/hq-po/{token}")
def share_hq_po(token: str):
    return _serve(token)


@router.get("/share/syp-po/{token}")
def share_syp_po(token: str):
    return _serve(token)
