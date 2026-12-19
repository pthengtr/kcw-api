"""Stamp HQ ICLOW ordered / undo that stamp. Never writes RECEIVED."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import text

from src.hq_po.guards import HqPoError

_ORDERED_N = "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) <> 'Y'"
_RECEIVED_N = "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'"
_NOT_CANCELED = "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'"


def _engine(site: str = "hq"):
    from src.transfer.writers._engine import writer_engine_for_branch

    return writer_engine_for_branch(site)


def _permission(exc: Exception) -> HqPoError | None:
    msg = str(exc)
    if "permission was denied" in msg and "ICMAS" in msg:
        return HqPoError(
            "iclow_permission_denied",
            "python_writer ยังไม่มีสิทธิ์เขียน dbo.ICMAS บน KSS — "
            "รัน scripts/sql/grant_hq_po_writer.sql ด้วย SQL admin",
        )
    if "permission was denied" in msg and "ICLOW" in msg:
        return HqPoError(
            "iclow_permission_denied",
            "python_writer ยังไม่มีสิทธิ์เขียน dbo.ICLOW บน KSS — "
            "รัน scripts/sql/grant_hq_po_writer.sql ด้วย SQL admin",
        )
    return None


def _clip(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _product(conn, bcode: str) -> dict[str, Any]:
    row = conn.execute(
        text(
            """
            SELECT TOP 1
              LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE,
              LTRIM(RTRIM(COALESCE(MCODE, ''))) AS MCODE,
              LTRIM(RTRIM(COALESCE(PCODE, ''))) AS PCODE,
              LTRIM(RTRIM(COALESCE(DESCR, ''))) AS DESCR,
              LTRIM(RTRIM(COALESCE(MODEL, ''))) AS MODEL,
              LTRIM(RTRIM(COALESCE(BRAND, ''))) AS BRAND,
              MAIN, SUB, PART, STATUS,
              LTRIM(RTRIM(COALESCE(SERIAL, ''))) AS SERIAL,
              LTRIM(RTRIM(COALESCE(EXMPT, ''))) AS EXMPT,
              LTRIM(RTRIM(COALESCE(LOCATION1, ''))) AS LOCATION1,
              QTYOH2,
              LTRIM(RTRIM(COALESCE(UI1, ''))) AS UI1,
              LTRIM(RTRIM(COALESCE(UI2, ''))) AS UI2,
              MTP2,
              PRICE1
            FROM dbo.ICMAS
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
            """
        ),
        {"bcode": bcode},
    ).mappings().first()
    return dict(row) if row else {}


def insert_ordered_lines(
    lines: list[dict[str, Any]], *, docno: str, on: date | None = None
) -> list[dict[str, Any]]:
    """Insert one already-ordered ICLOW row per AI line. Returns the lines with new ids."""
    if not lines:
        return []
    doc = (docno or "").strip()
    if not doc:
        raise HqPoError("bad_docno", "ไม่มีเลขที่ใบสั่งซื้อ")
    today = on or date.today()
    stored: list[dict[str, Any]] = []
    try:
        engine = _engine()
        with engine.begin() as conn:
            for line in lines:
                bcode = _clip(line.get("bcode"), 20)
                if not bcode:
                    raise HqPoError("not_confirmable", "ไม่มีรหัสสินค้า")
                vendor = _clip(line.get("vendor"), 10)
                if not vendor:
                    raise HqPoError("vendor_mismatch", f"{bcode} ไม่มีเจ้าหนี้")
                qty = _num(line.get("qty")) or 0.0
                if qty <= 0:
                    raise HqPoError("bad_qty", f"{bcode} จำนวนไม่ถูกต้อง")
                product = _product(conn, bcode)
                price = _num(product.get("PRICE1"))
                ui1 = _clip(product.get("UI1"), 10)
                ui2 = _clip(product.get("UI2"), 10)
                mtp2 = _num(product.get("MTP2")) or 1.0
                asked = _clip(line.get("ui"), 10)
                if asked and asked == ui2 and mtp2 > 1:
                    ui, mtp = ui2, mtp2
                else:
                    ui, mtp = (asked or ui1), 1.0
                descr = _clip(line.get("descr") or product.get("DESCR"), 60)
                params = {
                    "bcode": bcode,
                    "mcode": _clip(product.get("MCODE") or line.get("mcode"), 15),
                    "pcode": _clip(product.get("PCODE"), 15),
                    "descr": descr,
                    "model": _clip(product.get("MODEL"), 25),
                    "brand": _clip(product.get("BRAND"), 25),
                    "vendor": vendor,
                    "main": product.get("MAIN"),
                    "sub": product.get("SUB"),
                    "part": product.get("PART"),
                    "status": product.get("STATUS"),
                    "serial": _clip(product.get("SERIAL") or "N", 1) or "N",
                    "exmpt": _clip(product.get("EXMPT") or "N", 1) or "N",
                    "location1": _clip(product.get("LOCATION1"), 10),
                    "qtyoh": _num(product.get("QTYOH2")),
                    "qty": qty,
                    "ui": ui,
                    "mtp": mtp,
                    "price": price,
                    "amount": (price * qty) if price is not None else None,
                    "docdate": today,
                    "docno": _clip(doc, 15),
                }
                iclow_id = conn.execute(
                    text(
                        """
                        INSERT INTO dbo.ICLOW (
                          JOURMODE, BILLDATE, BCODE, MCODE, PCODE, DESCR, MODEL, BRAND,
                          VENDOR, MAIN, SUB, PART, STATUS, SERIAL, EXMPT, LOCATION1,
                          QTYOH, QTY, UI, MTP, PRICE, AMOUNT,
                          ORDERED, DOCDATE, DOCNO, RECEIVED, CANCELED, DONE
                        )
                        OUTPUT INSERTED.ID
                        VALUES (
                          '1', :docdate, :bcode, :mcode, :pcode, :descr, :model, :brand,
                          :vendor, :main, :sub, :part, :status, :serial, :exmpt, :location1,
                          :qtyoh, :qty, :ui, :mtp, :price, :amount,
                          'Y', :docdate, :docno, 'N', 'N', 'N'
                        )
                        """
                    ),
                    params,
                ).scalar()
                if not iclow_id:
                    raise HqPoError("iclow_insert_failed", f"เพิ่มแถว ICLOW ของ {bcode} ไม่สำเร็จ")
                saved = dict(line)
                saved["iclow_id"] = int(iclow_id)
                saved["bcode"] = bcode
                saved["vendor"] = vendor
                saved["qty"] = qty
                saved["descr"] = descr or None
                saved["ui"] = ui or None
                stored.append(saved)
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_insert_failed", str(exc)) from exc
    return stored


def cancel_created(lines: list[dict[str, Any]], *, docno: str) -> None:
    """Mark rows this app inserted as canceled. They must not fall back onto รอสั่งซื้อ."""
    doc = (docno or "").strip()
    if not doc:
        raise HqPoError("bad_docno", "ไม่มีเลขที่ใบสั่งซื้อ")
    if not lines:
        return
    try:
        engine = _engine()
        with engine.begin() as conn:
            for line in lines:
                result = conn.execute(
                    text(
                        f"""
                        UPDATE dbo.ICLOW
                        SET CANCELED = 'Y'
                        WHERE CONVERT(bigint, ID) = :iclow_id
                          AND LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(DOCNO,'')))) = :docno
                          AND {_RECEIVED_N}
                        """
                    ),
                    {"iclow_id": int(line["iclow_id"]), "docno": doc},
                )
                if result.rowcount != 1:
                    bcode = line.get("bcode") or line["iclow_id"]
                    raise HqPoError(
                        "revert_conflict",
                        f"ยกเลิก {bcode} ไม่ได้ เพราะรับแล้วหรือ DOCNO ไม่ตรง",
                    )
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc


def stamp_ordered(lines: list[dict[str, Any]], *, docno: str, on: date | None = None) -> None:
    """Set ORDERED, DOCNO, DOCDATE, and the chosen VENDOR on the given ICLOW ids."""
    if not lines:
        raise HqPoError("empty", "ไม่มีแถวให้สั่ง")
    doc = (docno or "").strip()
    if not doc:
        raise HqPoError("bad_docno", "ไม่มีเลขที่ใบสั่งซื้อ")
    today = on or date.today()
    try:
        engine = _engine()
        with engine.begin() as conn:
            for line in lines:
                vendor = _clip(line.get("vendor"), 10)
                if not vendor:
                    bcode = line.get("bcode") or line["iclow_id"]
                    raise HqPoError("vendor_mismatch", f"{bcode} ไม่มีเจ้าหนี้")
                result = conn.execute(
                    text(
                        f"""
                        UPDATE dbo.ICLOW
                        SET ORDERED = 'Y',
                            DOCNO = :docno,
                            DOCDATE = :docdate,
                            QTY = :qty,
                            VENDOR = :vendor,
                            UI = CASE WHEN :ui = N'' THEN UI ELSE :ui END,
                            MTP = COALESCE(:mtp, MTP),
                            AMOUNT = CASE WHEN PRICE IS NULL THEN AMOUNT ELSE PRICE * :qty END
                        WHERE CONVERT(bigint, ID) = :iclow_id
                          AND {_ORDERED_N}
                          AND {_RECEIVED_N}
                          AND {_NOT_CANCELED}
                        """
                    ),
                    {
                        "iclow_id": int(line["iclow_id"]),
                        "docno": doc[:40],
                        "docdate": today,
                        "qty": float(line["qty"]),
                        "vendor": vendor,
                        "ui": _clip(line.get("ui"), 10),
                        "mtp": _num(line.get("mtp")),
                    },
                )
                if result.rowcount != 1:
                    bcode = line.get("bcode") or line["iclow_id"]
                    raise HqPoError("stamp_conflict", f"สั่ง {bcode} ไม่ได้ เพราะแถว ICLOW เปลี่ยนไปแล้ว")
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc


def update_qtymin(bcode: str, qtymin: Any, *, site: str = "hq") -> dict[str, Any]:
    """Write ICMAS.QTYMIN (PARTS9 qtylo / L) on ``site`` (HQ or SYP).

    Accepts a positive reorder point, or exactly -1 for ไม่สั่งเพิ่ม. Zero and
    other negatives are refused. Unlike dismiss_waiting / นำออก, writing -1 here
    only updates QTYMIN — open waiting ICLOW rows are left alone (same as
    mark_no_reorder).

    After a positive L write, if on-hand is already ≤ L and no unreceived ICLOW
    row exists, open รอสั่ง immediately (same helper as transfer/sale ship).
    Covers hq-po, Parts9 Explorer, and hq-receive which all share this path.
    """
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    value = _num(qtymin)
    if value is None or value != value:
        raise HqPoError("missing", "สต็อกต่ำต้องเป็นตัวเลข")
    if value != -1 and value <= 0:
        raise HqPoError(
            "missing",
            "สต็อกต่ำต้องมากกว่า 0 หรือ -1 สำหรับไม่สั่งเพิ่ม",
        )
    from src.hq_po.stock import parts9_order_qty
    from src.transfer.writers.iclow_low import ensure_hq_low_stock_iclow

    before_qtymin = None
    waiting_iclow_id = None
    try:
        engine = _engine(site)
        with engine.begin() as conn:
            prior = conn.execute(
                text(
                    """
                    SELECT TOP 1 QTYMIN
                    FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code},
            ).mappings().first()
            if not prior:
                raise HqPoError("missing", f"ไม่พบ {code} ใน ICMAS")
            before_qtymin = prior.get("QTYMIN")
            product = conn.execute(
                text(
                    """
                    UPDATE dbo.ICMAS
                    SET QTYMIN = :qtymin
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code, "qtymin": value},
            )
            if product.rowcount < 1:
                raise HqPoError("missing", f"ไม่พบ {code} ใน ICMAS")
            row = conn.execute(
                text(
                    """
                    SELECT TOP 1 QTYGET, QTYMIN, QTYOH2
                    FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code},
            ).mappings().first()
            # Stock may already be ≤ the new L with no pending cut; open รอสั่ง now.
            if value > 0 and row is not None:
                qtyoh = _num(row.get("QTYOH2")) or 0.0
                waiting_iclow_id = ensure_hq_low_stock_iclow(
                    conn, bcode=code, qtyoh=qtyoh
                )
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc
    parts9 = None
    if row:
        parts9 = parts9_order_qty(
            qtyget=row.get("QTYGET"),
            qtymin=row.get("QTYMIN"),
            qtyoh=row.get("QTYOH2"),
        )
    return {
        "bcode": code,
        "qtymin": value,
        "qtymin_before": before_qtymin,
        "parts9_qty": parts9,
        "waiting_iclow_id": waiting_iclow_id,
    }


def mark_no_reorder(bcode: str) -> dict[str, Any]:
    """Set QTYMIN = -1 so later low-stock passes skip this code.

    Unlike dismiss_waiting, this does not cancel open รอสั่ง ICLOW rows —
    staff keep those and clear them themselves after switching to a substitute.
    """
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    before_qtymin = None
    try:
        engine = _engine()
        with engine.begin() as conn:
            prior = conn.execute(
                text(
                    """
                    SELECT TOP 1 QTYMIN
                    FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code},
            ).mappings().first()
            if not prior:
                raise HqPoError("missing", f"ไม่พบ {code} ใน ICMAS")
            before_qtymin = prior.get("QTYMIN")
            product = conn.execute(
                text(
                    """
                    UPDATE dbo.ICMAS
                    SET QTYMIN = -1
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code},
            )
            if product.rowcount < 1:
                raise HqPoError("missing", f"ไม่พบ {code} ใน ICMAS")
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc
    return {"bcode": code, "qtymin": -1, "qtymin_before": before_qtymin}


def dismiss_waiting(iclow_id: int) -> dict[str, Any]:
    """Take one product off รอสั่ง the way PARTS9 does.

    QTYMIN -1 is the legacy do-not-order mark, so a later low-stock pass does
    not open a new waiting row. The open unordered ICLOW rows for that product
    are set CANCELED='Y', which is what the legacy รอสั่งซื้อ list excludes.
    A ค้างรับ row (already ordered, not received) is left alone.
    """
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    if iclow_n <= 0:
        raise HqPoError("missing", "ไม่พบแถว ICLOW")
    canceled = 0
    bcode = ""
    before_qtymin = None
    try:
        engine = _engine()
        with engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT TOP 1
                      CONVERT(bigint, ID) AS ID,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) AS ORDERED,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) AS RECEIVED,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED
                    FROM dbo.ICLOW
                    WHERE CONVERT(bigint, ID) = :iclow_id
                    """
                ),
                {"iclow_id": iclow_n},
            ).mappings().first()
            if not row:
                raise HqPoError("missing", "ไม่พบแถว ICLOW")
            ordered = str(row.get("ORDERED") or "").strip().upper()
            received = str(row.get("RECEIVED") or "").strip().upper()
            canceled_flag = str(row.get("CANCELED") or "").strip().upper()
            bcode = str(row.get("BCODE") or "").strip()
            if not bcode:
                raise HqPoError("missing", "แถวนี้ไม่มีรหัสสินค้า")
            if canceled_flag == "Y":
                raise HqPoError("missing", "รายการนี้ถูกนำออกแล้ว")
            if received == "Y":
                raise HqPoError("already_received", "รับของแล้ว นำออกจากรอสั่งไม่ได้")
            if ordered == "Y":
                raise HqPoError("already_ordered", "รายการนี้อยู่ในค้างรับ ไม่ใช่รายการรอสั่ง")
            prior = conn.execute(
                text(
                    """
                    SELECT TOP 1 QTYMIN
                    FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": bcode},
            ).mappings().first()
            if not prior:
                raise HqPoError("missing", f"ไม่พบ {bcode} ใน ICMAS")
            before_qtymin = prior.get("QTYMIN")
            product = conn.execute(
                text(
                    """
                    UPDATE dbo.ICMAS
                    SET QTYMIN = -1
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": bcode},
            )
            if product.rowcount < 1:
                raise HqPoError("missing", f"ไม่พบ {bcode} ใน ICMAS")
            iclow = conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICLOW
                    SET CANCELED = 'Y'
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                      AND {_ORDERED_N}
                      AND {_RECEIVED_N}
                      AND {_NOT_CANCELED}
                    """
                ),
                {"bcode": bcode},
            )
            canceled = int(iclow.rowcount or 0)
            if canceled < 1:
                raise HqPoError("stamp_conflict", "นำออกไม่ได้ เพราะแถว ICLOW เปลี่ยนไปแล้ว")
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc
    return {
        "iclow_id": iclow_n,
        "bcode": bcode,
        "qtymin": -1,
        "qtymin_before": before_qtymin,
        "iclow_canceled": canceled,
    }


def cancel_waiting(iclow_id: int) -> dict[str, Any]:
    """Cancel one รอสั่ง ICLOW row without touching QTYMIN.

    Use when HQ on-hand has recovered above the low-stock point: the waiting
    row is stale, but the reorder point should stay so a later low-stock pass
    can open a new row. Unlike dismiss_waiting, this does not set QTYMIN = -1.
    """
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    if iclow_n <= 0:
        raise HqPoError("missing", "ไม่พบแถว ICLOW")
    bcode = ""
    try:
        engine = _engine()
        with engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT TOP 1
                      CONVERT(bigint, ID) AS ID,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) AS ORDERED,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) AS RECEIVED,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED
                    FROM dbo.ICLOW
                    WHERE CONVERT(bigint, ID) = :iclow_id
                    """
                ),
                {"iclow_id": iclow_n},
            ).mappings().first()
            if not row:
                raise HqPoError("missing", "ไม่พบแถว ICLOW")
            ordered = str(row.get("ORDERED") or "").strip().upper()
            received = str(row.get("RECEIVED") or "").strip().upper()
            canceled_flag = str(row.get("CANCELED") or "").strip().upper()
            bcode = str(row.get("BCODE") or "").strip()
            if canceled_flag == "Y":
                raise HqPoError("missing", "รายการนี้ถูกยกเลิกแล้ว")
            if received == "Y":
                raise HqPoError("already_received", "รับของแล้ว ยกเลิกรายการรอสั่งไม่ได้")
            if ordered == "Y":
                raise HqPoError("already_ordered", "รายการนี้อยู่ในค้างรับ ไม่ใช่รายการรอสั่ง")
            result = conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICLOW
                    SET CANCELED = 'Y'
                    WHERE CONVERT(bigint, ID) = :iclow_id
                      AND {_ORDERED_N}
                      AND {_RECEIVED_N}
                      AND {_NOT_CANCELED}
                    """
                ),
                {"iclow_id": iclow_n},
            )
            if result.rowcount != 1:
                raise HqPoError("stamp_conflict", "ยกเลิกไม่ได้ เพราะแถว ICLOW เปลี่ยนไปแล้ว")
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc
    return {"iclow_id": iclow_n, "bcode": bcode, "canceled": True}


def rewrite_waiting_vendor(iclow_id: int, vendor: str) -> None:
    """Put the original APMAS account back on a waiting row. Ordered rows stay put."""
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    if iclow_n <= 0:
        raise HqPoError("missing", "ไม่พบแถว ICLOW")
    acct = _clip(vendor, 10)
    if not acct:
        raise HqPoError("vendor_mismatch", "ไม่มีเจ้าหนี้")
    try:
        engine = _engine()
        with engine.begin() as conn:
            result = conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICLOW
                    SET VENDOR = :vendor
                    WHERE CONVERT(bigint, ID) = :iclow_id
                      AND {_ORDERED_N}
                      AND {_RECEIVED_N}
                      AND {_NOT_CANCELED}
                    """
                ),
                {"iclow_id": iclow_n, "vendor": acct},
            )
            if result.rowcount != 1:
                raise HqPoError(
                    "stamp_conflict",
                    "แก้เจ้าหนี้ไม่ได้ เพราะแถวถูกสั่งหรือรับแล้ว",
                )
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc


def cancel_incoming(iclow_id: int) -> None:
    """Drop one ค้างรับ row. CANCELED='Y' keeps it off รอสั่ง as well."""
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    if iclow_n <= 0:
        raise HqPoError("missing", "ไม่พบแถว ICLOW")
    try:
        engine = _engine()
        with engine.begin() as conn:
            result = conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICLOW
                    SET CANCELED = 'Y'
                    WHERE CONVERT(bigint, ID) = :iclow_id
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) = 'Y'
                      AND {_RECEIVED_N}
                      AND {_NOT_CANCELED}
                    """
                ),
                {"iclow_id": iclow_n},
            )
            if result.rowcount != 1:
                raise HqPoError("stamp_conflict", "นำออกจากค้างรับไม่ได้ เพราะรับแล้วหรือแถวเปลี่ยนไปแล้ว")
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc


def release_to_waiting(iclow_id: int) -> None:
    """Return one ค้างรับ row to รอสั่ง. Refuses a line PARTS9 already received."""
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    if iclow_n <= 0:
        raise HqPoError("missing", "ไม่พบแถว ICLOW")
    try:
        engine = _engine()
        with engine.begin() as conn:
            result = conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICLOW
                    SET ORDERED = 'N',
                        DOCNO = '',
                        DOCDATE = NULL
                    WHERE CONVERT(bigint, ID) = :iclow_id
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) = 'Y'
                      AND {_RECEIVED_N}
                      AND {_NOT_CANCELED}
                    """
                ),
                {"iclow_id": iclow_n},
            )
            if result.rowcount != 1:
                raise HqPoError("stamp_conflict", "ยกเลิกค้างรับไม่ได้ เพราะรับแล้วหรือแถวเปลี่ยนไปแล้ว")
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc


def revert_ordered(lines: list[dict[str, Any]], *, docno: str) -> None:
    """Clear our ORDERED stamp. Refuses rows PIMAS already received or that no longer carry our DOCNO."""
    doc = (docno or "").strip()
    if not doc:
        raise HqPoError("bad_docno", "ไม่มีเลขที่ใบสั่งซื้อ")
    try:
        engine = _engine()
        with engine.begin() as conn:
            for line in lines:
                result = conn.execute(
                    text(
                        f"""
                        UPDATE dbo.ICLOW
                        SET ORDERED = 'N',
                            DOCNO = '',
                            DOCDATE = NULL
                        WHERE CONVERT(bigint, ID) = :iclow_id
                          AND LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(DOCNO,'')))) = :docno
                          AND {_RECEIVED_N}
                        """
                    ),
                    {"iclow_id": int(line["iclow_id"]), "docno": doc},
                )
                if result.rowcount != 1:
                    bcode = line.get("bcode") or line["iclow_id"]
                    raise HqPoError(
                        "revert_conflict",
                        f"ยกเลิก {bcode} ไม่ได้ เพราะรับแล้วหรือ DOCNO ไม่ตรง",
                    )
    except HqPoError:
        raise
    except Exception as exc:
        denied = _permission(exc)
        if denied:
            raise denied from exc
        raise HqPoError("iclow_update_failed", str(exc)) from exc
