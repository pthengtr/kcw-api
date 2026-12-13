"""Purchase credit-note print sheet (KCCN / 7KCCN) — CNTAD layout, creditor side.

Read-only: never creates bills, changes status, or touches stock / AP.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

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

# Overlay audit may store tool actors (e.g. support-backfill); never print those.
_SYSTEM_DOCUMENT_ACTORS = frozenset(
    {
        "support-backfill",
        "unknown",
        "lan",
        "tailscale",
        "system",
        "hq",
    }
)


def is_system_document_actor(name: str) -> bool:
    """True for support/tool actors that must not appear as ผู้ออกเอกสาร."""
    raw = str(name or "").strip()
    if not raw:
        return True
    key = raw.lower()
    if key in _SYSTEM_DOCUMENT_ACTORS:
        return True
    return key.startswith("support-")


def _strip_display_noise(value: str) -> str:
    """Drop emoji/symbols from LINE display names; keep Thai + ASCII letters/digits."""
    kept: list[str] = []
    for ch in value:
        o = ord(ch)
        if ch.isspace():
            kept.append(" ")
        elif (
            (0x30 <= o <= 0x39)
            or (0x41 <= o <= 0x5A)
            or (0x61 <= o <= 0x7A)
            or (0x0E01 <= o <= 0x0E5B)
        ):
            kept.append(ch)
    return " ".join("".join(kept).split())


def _legal_full_name(actor: str) -> str:
    """Map LINE/SALE/nick text to employee first–last name only (no nick, no emoji).

    Uses ``ops.staff_profiles`` when ``actor`` is a LINE user id, otherwise the
    legacy display-name roster. Returns ``""`` when unmapped so the print sheet
    leaves the name line blank for handwriting.
    """
    raw = str(actor or "").strip()
    if not raw or is_system_document_actor(raw):
        return ""
    try:
        from src.staff.profiles import get_staff_profile, match_legacy_by_display_name
    except Exception:  # noqa: BLE001 - roster is best-effort for print only
        return ""

    profile = get_staff_profile(raw)
    if profile and profile.get("is_active"):
        full = str(profile.get("full_name") or "").strip()
        if full:
            return full

    candidates = [raw]
    cleaned = _strip_display_noise(raw)
    if cleaned and cleaned != raw:
        candidates.append(cleaned)
    for cand in candidates:
        hit = match_legacy_by_display_name(cand)
        if hit:
            full = str(hit.get("full_name") or "").strip()
            if full:
                return full
    return ""


def document_issuer_name(cn: dict[str, Any]) -> str:
    """Printable ผู้ออกเอกสาร: employee legal name only; blank when unknown.

    Resolves from document fields only (never the live reprint session):
    ``issuer_label`` / ``issuer`` → overlay ``created_by`` → PARTS9 ``sale`` /
    ``operator`` (SALE only when overlay actor is missing/system). LINE
    nicknames and emoji are never printed — only the roster first–last name.
    Unmapped overlay actors leave the signature name blank for handwriting.
    """
    for key in ("issuer_label", "issuer", "created_by"):
        candidate = str(cn.get(key) or "").strip()
        if not candidate or is_system_document_actor(candidate):
            continue
        # Known person on the document — do not fall through to SALE.
        return _legal_full_name(candidate)
    for key in ("sale", "operator"):
        candidate = str(cn.get(key) or "").strip()
        if not candidate or is_system_document_actor(candidate):
            continue
        legal = _legal_full_name(candidate)
        if legal:
            return legal
    return ""


def document_title(cn: dict[str, Any]) -> str:
    """Header title by CN kind (return vs shortfall)."""
    kind = str(cn.get("kind") or "shortfall").strip().lower()
    if kind == "return":
        return "ใบส่งคืนสินค้า / ใบลดหนี้"
    return "ใบแจ้งลดหนี้"


def is_internal_document(cn: dict[str, Any]) -> bool:
    """7KCCN still waiting on the vendor's tax credit note → internal use only."""
    status = str(cn.get("status") or "").strip().lower()
    billno = str(cn.get("cn_billno") or "").strip().upper()
    is_vat = bool(cn.get("is_vat")) or billno.startswith("7KCCN")
    return is_vat and status == "awaiting_vendor_doc"


def reason_text(cn: dict[str, Any]) -> str:
    reason = str(cn.get("reason") or "").strip()
    if reason:
        return reason
    kind = str(cn.get("kind") or "shortfall").strip().lower()
    if kind == "return":
        return "คืนสินค้า"
    return "สินค้ามาไม่ครบตามบิล"


def _abs_money(value: Any) -> Decimal:
    return money(abs(float(value or 0)))


def _receipt_beforetax(receipt: dict[str, Any] | None) -> Decimal:
    if not receipt:
        return money(0)
    raw = receipt.get("beforetax")
    if raw is not None and abs(float(raw or 0)) > 0:
        return _abs_money(raw)
    sub = abs(float(receipt.get("subtotal") or 0))
    if sub > 0:
        return money(sub)
    net = abs(float(receipt.get("net") or 0))
    tax = abs(float(receipt.get("tax") or receipt.get("vat") or 0))
    if net > 0 and tax > 0 and net >= tax:
        return money(net - tax)
    return money(net)


def credit_note_summary(
    cn: dict[str, Any], *, source_receipt: dict[str, Any] | None = None
) -> dict[str, Decimal]:
    """Pre-VAT original / correct / credit + VAT and inclusive credit total."""
    credit_before = _abs_money(cn.get("beforetax"))
    credit_tax = _abs_money(cn.get("tax"))
    credit_after = _abs_money(cn.get("aftertax"))
    if credit_after == 0 and (credit_before or credit_tax):
        credit_after = money(credit_before + credit_tax)
    elif credit_before == 0 and credit_after:
        if credit_tax and credit_after >= credit_tax:
            credit_before = money(credit_after - credit_tax)
        else:
            credit_before = credit_after

    kind = str(cn.get("kind") or "shortfall").strip().lower()
    posted_before = _receipt_beforetax(source_receipt)
    if kind == "return":
        # BN stays intact; correct remaining = original − returned.
        original_before = posted_before if posted_before > 0 else credit_before
        correct_before = money(max(Decimal("0"), original_before - credit_before))
    else:
        # Shortfall: BN was posted for received qty; vendor bill ≈ BN + CN.
        if posted_before > 0:
            correct_before = posted_before
            original_before = money(posted_before + credit_before)
        else:
            original_before = credit_before
            correct_before = money(0)

    return {
        "original_before": original_before,
        "correct_before": correct_before,
        "credit_before": credit_before,
        "credit_tax": credit_tax,
        "credit_after": credit_after,
    }


def _print_lines(cn: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize overlay lines for the shared CNTAD table helper."""
    out: list[dict[str, Any]] = []
    for ln in cn.get("lines") or []:
        qty = abs(float(ln.get("qty") or 0))
        if qty <= 0 and not (ln.get("bcode") or ln.get("descr") or ln.get("detail")):
            continue
        price = ln.get("price")
        if price is None:
            price = ln.get("cost") or ln.get("unit_cost_4dp") or 0
        amount = ln.get("amount")
        if amount is None:
            amount = qty * float(price or 0)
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


_RETURN_FOOTER_CSS = """
.rcp .cn-foot { margin-top:16px; font-size:14px; break-inside:avoid; page-break-inside:avoid; }
.rcp .cn-foot .method { display:grid; gap:6px; margin-bottom:10px; }
.rcp .cn-foot .method .row { display:flex; flex-wrap:wrap; align-items:baseline; gap:10px 18px; }
.rcp .cn-foot .method .opt { display:inline-flex; align-items:baseline; gap:6px; white-space:nowrap; }
.rcp .cn-foot .method .blank {
  display:inline-block; min-width:10rem; border-bottom:1px solid #111; min-height:1.15rem;
  padding:0 4px; vertical-align:baseline;
}
.rcp .cn-foot .cert {
  margin:10px 0 4px; padding:8px 10px; border:1px solid #333; font-size:14px; line-height:1.45;
}
"""


def _mark(checked: bool) -> str:
    return "☑" if checked else "☐"


def _return_method_footer(cn: dict[str, Any]) -> str:
    """Wet-sign footer for ใบส่งคืนสินค้า: return method, date, and receipt cert."""
    method = str(cn.get("return_method") or "").strip().lower()
    carrier = str(cn.get("carrier_name") or cn.get("transport_name") or "").strip()
    sale_pickup = method in {"sale", "sale_pickup", "salesperson", "self"}
    by_carrier = method in {"carrier", "transport", "shipping"} or (
        bool(carrier) and not sale_pickup
    )
    return_date = thai_date(
        cn.get("return_date") or cn.get("returned_at") or cn.get("ship_date") or ""
    )
    return f"""
  <div class="cn-foot">
    <div class="method">
      <div class="row">
        <strong>วิธีส่งคืนสินค้า:</strong>
        <span class="opt">{_mark(by_carrier)} ขนส่ง (ระบุชื่อขนส่ง)
          <span class="blank">{esc(carrier) if by_carrier else ""}</span></span>
        <span class="opt">{_mark(sale_pickup)} เซลล์มารับเอง</span>
      </div>
      <div class="row">
        <strong>วันที่ส่งคืน:</strong>
        <span class="blank" style="min-width:8rem">{return_date}</span>
      </div>
    </div>
    <div class="cert">ขอรับรองว่าได้รับสินค้าคืนถูกต้องและครบถ้วนตามรายการข้างต้นแล้ว</div>
  </div>"""


def render_credit_note_sheet(
    cn: dict[str, Any],
    *,
    source_receipt: dict[str, Any] | None = None,
    autoprint: bool = True,
) -> str:
    """CNTAD-style HTML for a purchase credit note (เจ้าหนี้ / KCCN / 7KCCN).

    ``autoprint=False`` is for modal/preview viewing (same sheet, no print dialog).
    """
    lines = _print_lines(cn)
    summary = credit_note_summary(cn, source_receipt=source_receipt)
    title = document_title(cn)
    internal = is_internal_document(cn)
    reason = reason_text(cn)
    kind = str(cn.get("kind") or "shortfall").strip().lower()
    is_return = kind == "return"
    signed_on = thai_date(
        cn.get("vendor_cn_date")
        or cn.get("completed_at")
        or cn.get("created_at")
        or (source_receipt or {}).get("receive_date")
        or (source_receipt or {}).get("vendor_bill_date")
    )
    issuer = document_issuer_name(cn)

    vendor_name = (
        cn.get("vendor_name")
        or (source_receipt or {}).get("vendor_name")
        or ""
    )
    vendor_acctno = (
        cn.get("vendor_acctno")
        or (source_receipt or {}).get("vendor_acctno")
        or ""
    )
    source_billno = (
        cn.get("source_pimas_billno")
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
    vendor_cn_no = str(cn.get("vendor_cn_no") or "").strip()
    vendor_cn_date = thai_date(cn.get("vendor_cn_date"))

    left = (
        "<div class='side'>"
        + meta_row("เจ้าหนี้", esc(vendor_name))
        + meta_row("รหัสเจ้าหนี้", esc(vendor_acctno))
        + "</div>"
    )
    right_bits = [
        meta_row("เลขที่", esc(cn.get("cn_billno"))),
        meta_row("วันที่", signed_on),
        meta_row("อ้างอิงบิลซื้อ", esc(source_billno)),
        meta_row("วันที่บิลอ้างอิง", thai_date(source_date)),
    ]
    if vendor_cn_no:
        right_bits.append(meta_row("เลขที่ใบลดหนี้เจ้าหนี้", esc(vendor_cn_no)))
        if vendor_cn_date:
            right_bits.append(meta_row("วันที่ใบลดหนี้เจ้าหนี้", vendor_cn_date))
    right = "<div class='side'>" + "".join(right_bits) + "</div>"

    internal_banner = ""
    if internal:
        internal_banner = (
            "<div class='internal' style='text-align:center;font-weight:700;"
            "margin:4px 0 8px;padding:6px 8px;border:1px dashed #333;'>"
            "เอกสารภายใน — รอเอกสารจากเจ้าหนี้"
            "</div>"
        )

    is_vat = bool(cn.get("is_vat")) or str(cn.get("cn_billno") or "").upper().startswith(
        "7KCCN"
    )
    vat_row = ""
    if is_vat or summary["credit_tax"]:
        vat_row = (
            f"<div class='row'><span>VAT 7%</span>"
            f"<span>{fmt_money(summary['credit_tax'])}</span></div>"
        )

    cn_box = (
        "<div class='cn-box'>"
        f"<div class='reason'><span class='k'>เหตุผลที่ออกใบลดหนี้</span>"
        f"<span class='v'>{esc(reason) or '—'}</span></div>"
        f"<div class='row'><span>มูลค่าตามบิลซื้อเดิม (ก่อน VAT)</span>"
        f"<span>{fmt_money(summary['original_before'])}</span></div>"
        f"<div class='row'><span>มูลค่าที่ถูกต้อง (ก่อน VAT)</span>"
        f"<span>{fmt_money(summary['correct_before'])}</span></div>"
        f"<div class='row'><span>ผลต่างที่ลดหนี้ (ก่อน VAT)</span>"
        f"<span>{fmt_money(summary['credit_before'])}</span></div>"
        f"{vat_row}"
        f"<div class='row net'><span>รวมยอดลดหนี้{' (รวม VAT)' if is_vat else ''}</span>"
        f"<span>{fmt_money(summary['credit_after'])}</span></div>"
        "</div>"
    )
    foot = _return_method_footer(cn) if is_return else ""
    if is_return:
        signs = "".join(
            (
                _signature("ผู้ออกเอกสาร", name=issuer, signed_on=signed_on),
                _signature("ผู้ส่งคืนสินค้า"),
                _signature("ผู้รับคืนสินค้า"),
            )
        )
    else:
        signs = "".join(
            (
                _signature("ผู้ออกเอกสาร", name=issuer, signed_on=signed_on),
                _signature("ผู้อนุมัติเอกสาร", signed_on=signed_on),
                _signature("ผู้รับเอกสาร"),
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
    extra_css = _RETURN_FOOTER_CSS if is_return else ""
    return f"""<!doctype html>
<html lang="th"><head><meta charset="utf-8">
<title></title>
<style>{CSS}{extra_css}</style></head><body>
<div class="rcp">
  <div class="co">{esc(COMPANY['name'])}</div>
  <div class="addr">{esc(COMPANY['address'])}<br>{esc(COMPANY['phone'])}<br>{esc(COMPANY['tax'])}</div>
  <div class="title">{esc(title)}</div>
  {internal_banner}
  <div class="meta">{left}{right}</div>
  <table>
    <thead><tr>
      <th class="ctr">#</th><th>รหัสสินค้า</th><th>รายการ</th>
      <th class="num">ราคา/หน่วย</th><th class="num">จำนวน</th><th class="ctr">หน่วย</th>
      <th class="num">รวมยอดเงิน</th>
    </tr></thead>
    <tbody>{line_rows_html(lines)}</tbody>
  </table>
  {cn_box}
  {foot}
  <div class="sign">{signs}</div>
</div>
{boot}
</body></html>"""
