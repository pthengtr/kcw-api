"""Payable amount of a delivery-note bill whose tax invoice has been matched.

HQ receive posts a delivery note (บิลรอใบกำกับภาษี) to PARTS9 as an ex-VAT GR
(``JOURMODE=2``, ``TAX=0``). Matching the tax invoice adds a separate paid
``JOURMODE=0`` document for the VAT and leaves the GR unchanged, because VAT on both
would be claimed twice. The supplier is still owed the VAT, so pay-notes adds it here.
See docs/hq-receive-gr-jm0.md §4.
"""

from __future__ import annotations

from typing import Any

from src.pay_notes.db import get_pay_notes_supabase_client, matched_delivery_note_vat


class MatchedVatError(RuntimeError):
    """The matched tax invoices could not be read, so the payable is unknown."""


def _is_gr_shape(bill: dict[str, Any]) -> bool:
    return str(bill.get("JOURMODE") or "").strip() == "2" and not float(bill.get("TAX") or 0)


def with_matched_vat(bills: list[dict[str, Any]], acctno: str = "") -> list[dict[str, Any]]:
    """Bills with VAT added to ``AFTERTAX`` where the tax invoice is fully matched.

    Those bills also become ``JOURMODE=1``: they are VAT purchases for the note and its
    voucher number. ``PIMAS`` is not changed. A bill still waiting for all or part of
    its tax invoice keeps its PARTS9 amount.

    ``acctno`` is the vendor of every bill; omit it to use each row's ACCTNO. Raises
    ``MatchedVatError`` rather than return amounts that may be short.
    """

    def key(bill: dict[str, Any]) -> tuple[str, str]:
        return (
            str(acctno or bill.get("ACCTNO") or "").strip(),
            str(bill.get("BILLNO") or "").strip(),
        )

    keys = [key(b) for b in bills if _is_gr_shape(b)]
    if not keys:
        return bills
    try:
        vat = matched_delivery_note_vat(get_pay_notes_supabase_client(), keys)
    except Exception as exc:
        raise MatchedVatError(
            "ตรวจสอบการจับคู่ใบกำกับภาษีไม่ได้ ยอดบิลอาจยังไม่รวม VAT — กรุณาลองใหม่อีกครั้ง"
        ) from exc
    out = []
    for bill in bills:
        extra = vat.get(key(bill)) if _is_gr_shape(bill) else None
        if extra:
            bill = {
                **bill,
                "AFTERTAX": round(float(bill.get("AFTERTAX") or 0) + extra, 2),
                "JOURMODE": "1",
                "matched_vat": extra,
            }
        out.append(bill)
    return out


def note_bills_as_billed(
    bills: list[dict[str, Any]], acctno: str, billamt: float
) -> list[dict[str, Any]]:
    """Bills on an existing note, at the amounts its ``BILLAMT`` was summed from.

    A note made before the match holds ex-VAT amounts; adding VAT to its lines would
    make them disagree with the note total and with what was paid.
    """
    out = with_matched_vat(bills, acctno)
    total = sum(float(b.get("AFTERTAX") or 0) for b in out)
    return out if abs(total - float(billamt or 0)) <= 0.011 else bills
