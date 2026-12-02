"""SYP PO PDF rendering via the HQ PO Chrome pipeline (no duplicate launcher)."""

from __future__ import annotations

import re
from typing import Any

from src.hq_po.guards import HqPoError
from src.hq_po.pdf import html_to_pdf, inline_remote_images, wrap_sheet_document
from src.ops.po_sheet import build_po_sheet_forms

_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def po_pdf_filename(docno: str) -> str:
    safe = _UNSAFE_NAME.sub("-", (docno or "").strip()).strip("-._") or "PO"
    return f"{safe}.pdf"


def build_po_sheet_pdf(payload: dict[str, Any], variant: str = "simple") -> tuple[bytes, str]:
    """Return (pdf_bytes, filename) for the SYP PO sheet variant."""
    forms = build_po_sheet_forms(payload)
    key = "full_html" if str(variant or "").strip().lower() == "full" else "simple_html"
    fragment = forms.get(key) or ""
    if not fragment.strip():
        raise HqPoError("empty", "ไม่มีรายการสำหรับใบสั่งซื้อ")
    doc = inline_remote_images(wrap_sheet_document(fragment))
    pdf = html_to_pdf(doc)
    header = payload.get("header") or payload
    docno = str(header.get("docno") or payload.get("docno") or "").strip()
    return pdf, po_pdf_filename(docno)
