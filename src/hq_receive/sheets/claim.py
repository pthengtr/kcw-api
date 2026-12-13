"""Warranty claim print sheet (KCWN / 7KCWN) — same layout as ใบส่งคืนสินค้า.

Read-only: never creates bills, changes claim status, or touches stock / AP.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from src.hq_receive.sheets.credit_note import (
    document_issuer_name,
    is_system_document_actor,
)
from src.online_sale.sheets.common import (
    COMPANY,
    CSS,
    esc,
    fmt_money,
    line_rows_html,
    meta_row,
    thai_date,
)
from src.online_sale.vat import money

DOCUMENT_TITLE = "ใบส่งเคลมสินค้า"


def document_title(_claim: dict[str, Any] | None = None) -> str:
    return DOCUMENT_TITLE


def reason_text(claim: dict[str, Any]) -> str:
    reason = str(claim.get("reason") or "").strip()
    return reason or "เคลมสินค้า"


def _abs_money(value: Any) -> Decimal:
    return money(abs(float(value or 0)))


def claim_is_vat(claim: dict[str, Any]) -> bool:
    return bool(claim.get("is_vat")) or str(claim.get("wn_billno") or "").upper().startswith(
        "7KCWN"
    )


def claim_cost_summary(claim: dict[str, Any]) -> dict[str, Decimal]:
    """Reference cost totals from claim lines (AP stays 0)."""
    before = money(0)
    for ln in claim.get("lines") or []:
        qty = abs(float(ln.get("qty_claimed") or ln.get("qty") or 0))
        if qty <= 0:
            continue
        unit = float(
            ln.get("unit_cost")
            if ln.get("unit_cost") is not None
            else (ln.get("cost") or ln.get("price") or 0)
        )
        before = money(before + money(qty * abs(unit)))
    is_vat = claim_is_vat(claim)
    tax = money(before * Decimal("0.07")) if is_vat and before else money(0)
    after = money(before + tax) if is_vat else before
    return {
        "cost_before": before,
        "cost_tax": tax,
        "cost_after": after,
    }


def _print_lines(claim: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize claim lines for the shared CNTAD table helper."""
    out: list[dict[str, Any]] = []
    for ln in claim.get("lines") or []:
        qty = abs(float(ln.get("qty_claimed") or ln.get("qty") or 0))
        if qty <= 0 and not (ln.get("bcode") or ln.get("descr") or ln.get("detail")):
            continue
        price = ln.get("unit_cost")
        if price is None:
            price = ln.get("cost") or ln.get("price") or 0
        amount = qty * abs(float(price or 0))
        out.append(
            {
                "bcode": ln.get("bcode") or "",
                "detail": ln.get("detail") or ln.get("descr") or "",
                "descr": ln.get("descr") or ln.get("detail") or "",
                "price": price,
                "qty": qty,
                "ui": ln.get("ui") or "",
                "amount": abs(float(amount or 0)),
            }
        )
    return out


def _signature(title: str, *, name: str = "", signed_on: str = "") -> str:
    name_cell = esc(name) if name else ""
    date_cell = esc(signed_on) if signed_on else ""
    return f"""
    <section>
      <h3>{esc(title)}</h3>
      <div class="hand"></div>
      <div class="sig-fields">
        <span>ลายมือชื่อ</span><span class="line"></span>
        <span>ชื่อ</span><span class="line">{name_cell}</span>
        <span>วันที่</span><span class="line">{date_cell}</span>
      </div>
    </section>"""


def render_claim_sheet(
    claim: dict[str, Any],
    *,
    source_receipt: dict[str, Any] | None = None,
    autoprint: bool = True,
) -> str:
    """CNTAD-style HTML for a warranty claim (KCWN / 7KCWN).

    ``autoprint=False`` is for modal/preview viewing (same sheet, no print dialog).
    """
    lines = _print_lines(claim)
    summary = claim_cost_summary(claim)
    title = document_title(claim)
    reason = reason_text(claim)
    is_vat = claim_is_vat(claim)
    signed_on = thai_date(
        claim.get("created_at")
        or claim.get("updated_at")
        or (source_receipt or {}).get("receive_date")
        or (source_receipt or {}).get("vendor_bill_date")
        or ""
    )
    issuer = document_issuer_name(claim)

    vendor_name = (
        claim.get("vendor_name")
        or (source_receipt or {}).get("vendor_name")
        or ""
    )
    vendor_acctno = (
        claim.get("vendor_acctno")
        or (source_receipt or {}).get("vendor_acctno")
        or ""
    )
    source_billno = (
        claim.get("source_pimas_billno")
        or (source_receipt or {}).get("pimas_billno")
        or (source_receipt or {}).get("kcw_billno")
        or ""
    )
    source_date = (
        (source_receipt or {}).get("vendor_bill_date")
        or (source_receipt or {}).get("receive_date")
        or (source_receipt or {}).get("confirmed_at")
        or ""
    )

    left = (
        "<div class='side'>"
        + meta_row("เจ้าหนี้", esc(vendor_name))
        + meta_row("รหัสเจ้าหนี้", esc(vendor_acctno))
        + "</div>"
    )
    right = (
        "<div class='side'>"
        + meta_row("เลขที่", esc(claim.get("wn_billno")))
        + meta_row("วันที่", signed_on)
        + meta_row("อ้างอิงบิลซื้อ", esc(source_billno))
        + meta_row("วันที่บิลอ้างอิง", thai_date(source_date))
        + "</div>"
    )

    vat_row = ""
    if is_vat or summary["cost_tax"]:
        vat_row = (
            f"<div class='row'><span>VAT 7% (อ้างอิง)</span>"
            f"<span>{fmt_money(summary['cost_tax'])}</span></div>"
        )

    claim_box = (
        "<div class='cn-box'>"
        f"<div class='reason'><span class='k'>เหตุผลการเคลม</span>"
        f"<span class='v'>{esc(reason) or '—'}</span></div>"
        f"<div class='row'><span>มูลค่าต้นทุนอ้างอิง (ก่อน VAT)</span>"
        f"<span>{fmt_money(summary['cost_before'])}</span></div>"
        f"{vat_row}"
        f"<div class='row'><span>รวมมูลค่าต้นทุนอ้างอิง{' (รวม VAT)' if is_vat else ''}</span>"
        f"<span>{fmt_money(summary['cost_after'])}</span></div>"
        f"<div class='row net'><span>ยอดเจ้าหนี้ (ไม่กระทบ)</span>"
        f"<span>{fmt_money(_abs_money(0))}</span></div>"
        "</div>"
    )
    signs = "".join(
        (
            _signature("ผู้ออกเอกสาร", name=issuer, signed_on=signed_on),
            _signature("ผู้ส่งเคลม"),
            _signature("ผู้รับเคลม"),
        )
    )
    if autoprint:
        boot = (
            "<script>window.onload=function(){"
            "document.title='';"
            "setTimeout(function(){window.print();},200);"
            "};</script>"
        )
    else:
        boot = "<script>window.onload=function(){document.title='';};</script>"
    return f"""<!doctype html>
<html lang="th"><head><meta charset="utf-8">
<title></title>
<style>{CSS}</style></head><body>
<div class="rcp">
  <div class="co">{esc(COMPANY['name'])}</div>
  <div class="addr">{esc(COMPANY['address'])}<br>{esc(COMPANY['phone'])}<br>{esc(COMPANY['tax'])}</div>
  <div class="title">{esc(title)}</div>
  <div class="meta">{left}{right}</div>
  <table>
    <thead><tr>
      <th class="ctr">#</th><th>รหัสสินค้า</th><th>รายการ</th>
      <th class="num">ราคา/หน่วย</th><th class="num">จำนวน</th><th class="ctr">หน่วย</th>
      <th class="num">รวมยอดเงิน</th>
    </tr></thead>
    <tbody>{line_rows_html(lines)}</tbody>
  </table>
  {claim_box}
  <div class="sign">{signs}</div>
</div>
{boot}
</body></html>"""


__all__ = [
    "DOCUMENT_TITLE",
    "claim_cost_summary",
    "claim_is_vat",
    "document_issuer_name",
    "document_title",
    "is_system_document_actor",
    "reason_text",
    "render_claim_sheet",
]
