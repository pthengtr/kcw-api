
# ---- v0.4 additional payload helpers ----
from __future__ import annotations

from typing import Any

from src.hq_receive.guards import HqReceiveError

def vendor_pref_payload(acctno: str) -> dict[str, Any]:
    from src.hq_receive import db_v2

    return {"pref": db_v2.get_vendor_pref(acctno)}


def save_vendor_pref_payload(payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    from src.hq_receive import db_v2

    return {"pref": db_v2.save_vendor_pref({**payload, "updated_by": actor})}


def sticker_pref_payload(bcode: str) -> dict[str, Any]:
    from src.hq_receive import db_v2

    return {"pref": db_v2.get_sticker_pref(bcode)}


def save_sticker_pref_payload(payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    from src.hq_receive import db_v2

    return {"pref": db_v2.save_sticker_pref({**payload, "updated_by": actor})}


def list_sticker_prefs_payload() -> dict[str, Any]:
    from src.hq_receive import db_v2

    prefs = db_v2.list_sticker_prefs()
    return {"prefs": prefs, "count": len(prefs)}


def close_po_lines_payload(iclow_ids: list[int], *, actor: str, reason: str = "") -> dict[str, Any]:
    """Manual PO close: CANCELED='Y' on ICLOW + ledger audit. Stock/AP untouched."""
    from src.hq_receive import db_v2
    from src.transfer.writers._engine import writer_engine_for_branch
    from sqlalchemy import text as _text

    if not iclow_ids:
        raise HqReceiveError("missing_iclow", "ระบุรายการ PO ที่จะปิดยอด")
    engine = writer_engine_for_branch("hq")
    closed: list[dict[str, Any]] = []
    try:
        with engine.begin() as conn:
            for raw in iclow_ids:
                iclow_id = int(raw)
                row = conn.execute(
                    _text(
                        """
                        SELECT CONVERT(bigint, ID) AS ID, CONVERT(float, COALESCE(QTY,0)) AS QTY
                        FROM dbo.ICLOW WITH (UPDLOCK, HOLDLOCK)
                        WHERE CONVERT(bigint, ID) = :id
                        """
                    ),
                    {"id": iclow_id},
                ).mappings().first()
                if not row:
                    raise HqReceiveError("iclow_missing", f"ไม่พบรายการ PO #{iclow_id}")
                open_qty = float(row.get("QTY") or 0)
                updated = conn.execute(
                    _text(
                        """
                        UPDATE dbo.ICLOW
                        SET CANCELED = 'Y'
                        WHERE CONVERT(bigint, ID) = :id
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
                        """
                    ),
                    {"id": iclow_id},
                )
                if updated.rowcount != 1:
                    raise HqReceiveError("iclow_conflict", f"ปิดยอด PO #{iclow_id} ไม่สำเร็จ (รับไปแล้วหรือยกเลิกแล้ว)")
                ledger = db_v2.get_po_ledger(iclow_id) or {}
                closed.append(
                    db_v2.upsert_po_ledger({
                        "iclow_id": iclow_id,
                        "po_docno": ledger.get("po_docno"),
                        "bcode": ledger.get("bcode"),
                        "vendor_acctno": ledger.get("vendor_acctno"),
                        "ordered_orig_qty": ledger.get("ordered_orig_qty") or open_qty,
                        "received_cum_qty": ledger.get("received_cum_qty", 0),
                        "canceled_qty": open_qty,
                        "closed_reason": (reason or "manual close")[:80],
                        "closed_by": actor,
                    })
                )
    except HqReceiveError:
        raise
    except Exception as exc:  # pragma: no cover - DB errors surface as 500
        raise HqReceiveError("sql_error", str(exc)) from exc
    return {"closed": closed, "count": len(closed)}


def scan_product_payload(bcode: str) -> dict[str, Any]:
    """Product-first scan: identity + open PO lines for one BCODE."""
    from src.hq_receive.iclow_open import list_open_lines
    from src.hq_po.iclow_read import fetch_sheet_products

    code = (bcode or "").strip()
    if not code:
        raise HqReceiveError("missing_bcode", "ไม่มีรหัสสินค้า")
    products = fetch_sheet_products([code]) or {}
    product = products.get(code) or {}
    open_lines = [ln for ln in list_open_lines(q=code) if str(ln.get("bcode") or "").strip() == code]
    return {"bcode": code, "product": product, "open_lines": open_lines, "count": len(open_lines)}


def tax_doc_create_payload(payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    from src.hq_receive import doctax

    return doctax.create_tax_invoice(
        vendor_acctno=str(payload.get("vendor_acctno") or ""),
        tax_inv_no=str(payload.get("tax_inv_no") or ""),
        tax_inv_date=payload.get("tax_inv_date"),
        received_date=payload.get("received_date"),
        doc_base=float(payload.get("doc_base") or 0),
        doc_vat=float(payload.get("doc_vat") or 0),
        doc_net=float(payload.get("doc_net") or 0),
        receipt_ids=list(payload.get("receipt_ids") or []),
        proof_paths=list(payload.get("proof_paths") or []),
        actor=actor,
        tax_month=payload.get("tax_month"),
        line_allocations=list(payload.get("line_allocations") or []) or None,
        accept_variance=bool(payload.get("accept_variance")),
    )


def tax_doc_list_payload(*, vendor_acctno: str = "") -> dict[str, Any]:
    from src.hq_receive import doctax

    return doctax.list_tax_docs(vendor_acctno=vendor_acctno)


def open_do_payload(*, vendor_acctno: str = "") -> dict[str, Any]:
    from src.hq_receive import doctax

    return doctax.open_do_payload(vendor_acctno=vendor_acctno)


def queue_payload(
    *,
    status: str = "open",
    kind: str = "",
    q: str = "",
    page: int = 1,
    page_size: int = 30,
) -> dict[str, Any]:
    from src.hq_receive import doctax

    return doctax.queue_payload(
        status=status, kind=kind, q=q, page=page, page_size=page_size
    )


def resolve_follow_up_payload(fid: str, *, actor: str) -> dict[str, Any]:
    from src.hq_receive import doctax

    return {"follow_up": doctax.resolve_follow_up(fid, actor=actor)}
