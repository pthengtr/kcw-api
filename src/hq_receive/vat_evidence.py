"""Best-effort VAT register evidence rekey after HQ-receive amend.

Purchase VAT ``line_key`` is md5(branch|side|sheet|bill_no|bill_date|source_ref).
Editing receive date or cash↔credit changes that key; invoice/receipt files stay on
the old key unless moved. This module calls ``ops.rekey_vat_line_evidence`` after a
successful PARTS9 amend. Failures are logged and never fail the amend.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime
from typing import Any

from src.hq_receive.db import get_hq_receive_supabase_client
from src.hq_receive.writers.receive_pimas import BOOKNO_CASH, BOOKNO_CREDIT, _is_vat

logger = logging.getLogger(__name__)


def purchase_vat_sheet_from_pay_method(pay_method: object) -> str:
    raw = str(pay_method or "credit").strip().lower()
    if raw in {"cash", "ชำระสด", "สด"}:
        return "สด"
    return "เครดิต"


def purchase_vat_sheet_from_bookno(bookno: object) -> str | None:
    raw = str(bookno or "").strip()
    if raw.endswith(".0"):
        raw = raw[:-2]
    if not raw:
        return "Unknown"
    if raw in {"1", "1_0", BOOKNO_CREDIT}:
        return "เครดิต"
    if raw in {"2", "2_0", BOOKNO_CASH}:
        return "สด"
    if raw in {"5", "5_0"}:
        return "ลดหนี้ซื้อ"
    if raw in {"6", "6_0"}:
        return "เพิ่มหนี้ซื้อ"
    return None


def vat_line_key(
    *,
    branch: str,
    side: str,
    sheet: str,
    bill_no: str,
    bill_date: str,
    source_ref: str = "",
) -> str:
    raw = "|".join(
        [branch, side, sheet, bill_no, bill_date, source_ref or ""]
    )
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _iso_date(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    return text[:10]


def _receipt_bill_date(receipt: dict[str, Any]) -> str | None:
    # Amend writes PIMAS.BILLDATE from receive_date (same as the VAT book).
    return _iso_date(receipt.get("receive_date")) or _iso_date(
        receipt.get("vendor_bill_date")
    )


def _receipt_tax(receipt: dict[str, Any]) -> float:
    try:
        return float(receipt.get("tax") or 0)
    except (TypeError, ValueError):
        return 0.0


def rekey_vat_evidence_after_amend(
    *,
    old_receipt: dict[str, Any],
    new_receipt: dict[str, Any],
    pimas_billno: str,
    old_pimas_billno: str | None = None,
    branch: str = "HQ",
) -> bool:
    """Move VAT evidence from the pre-amend line_key to the post-amend key.

    Returns True when the RPC reported a successful move. Never raises.
    """
    new_bill = str(pimas_billno or "").strip().upper()
    old_bill = str(old_pimas_billno or pimas_billno or "").strip().upper()
    if not new_bill or new_bill == "(PREVIEW)":
        return False
    if not old_bill or old_bill == "(PREVIEW)":
        old_bill = new_bill

    old_date = _receipt_bill_date(old_receipt)
    new_date = _receipt_bill_date(new_receipt)
    if not old_date or not new_date:
        return False

    old_sheet = purchase_vat_sheet_from_pay_method(old_receipt.get("pay_method"))
    new_sheet = purchase_vat_sheet_from_pay_method(new_receipt.get("pay_method"))

    # Non-VAT purchases are not in the VAT purchase book.
    if not _is_vat(_receipt_tax(new_receipt), new_receipt):
        return False

    old_key = vat_line_key(
        branch=branch,
        side="purchase",
        sheet=old_sheet,
        bill_no=old_bill,
        bill_date=old_date,
    )
    new_key = vat_line_key(
        branch=branch,
        side="purchase",
        sheet=new_sheet,
        bill_no=new_bill,
        bill_date=new_date,
    )
    if old_key == new_key:
        return False

    try:
        client = get_hq_receive_supabase_client()
        resp = (
            client.schema("ops")
            .rpc(
                "rekey_vat_line_evidence",
                {
                    "p_from": old_key,
                    "p_to": new_key,
                    "p_doc_type": new_sheet,
                    "p_bill_no": new_bill,
                    "p_bill_date": new_date,
                },
            )
            .execute()
        )
        moved = resp.data is True
        if moved:
            logger.info(
                "vat evidence rekeyed %s → %s (bill %s→%s %s→%s %s→%s)",
                old_key,
                new_key,
                old_bill,
                new_bill,
                old_sheet,
                new_sheet,
                old_date,
                new_date,
            )
        return moved
    except Exception:
        logger.warning(
            "vat evidence rekey failed for bill %s→%s (%s → %s)",
            old_bill,
            new_bill,
            old_key,
            new_key,
            exc_info=True,
        )
        return False
