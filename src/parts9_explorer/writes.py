"""Write helpers for PARTS9 Explorer product edit / waiting / images / delete.

ICMAS/ICLOW edits target the branch the operator picked (``site`` = HQ or SYP); there is no
silent HQ default, so an SYP edit can never land on HQ. Creating a product is HQ only.
Deleting a wrong BCODE is admin-only and requires zero stock and zero SIDET/PIDET/PODET/ICLOW
rows on both HQ and SYP. Extra numbers and photos are shared by BCODE (Supabase), not per
branch. Reuses hq-receive create/update, hq-po QTYMIN, transfer ICLOW insert, and LINE image
storage helpers.
"""

from __future__ import annotations

import logging
import threading
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.hq_po.config import get_hq_po_settings
from src.hq_po.guards import HqPoError
from src.hq_po.service import update_product_qtymin
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.icmas_create import create_product, update_product
from src.transfer.writers._engine import (
    transfer_write_permission_hint,
    writer_engine_for_branch,
)
from src.transfer.writers.iclow_low import (
    force_insert_waiting_iclow,
    open_iclow_id,
)


logger = logging.getLogger(__name__)


class ExplorerWriteError(Exception):
    def __init__(self, code: str, message: str, *, extra: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra or {}


_NOT_CANCELED = "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'"
_NOT_RECEIVED = "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'"
_ORDERED_N = "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) <> 'Y'"


def _require_stamp(*, action: str) -> None:
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise ExplorerWriteError(
            "stamp_disabled",
            f"ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่{action}",
        )


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


_put_waiting_lock = threading.Lock()


def normalize_site(site: Any) -> str:
    """``hq`` / ``syp``; anything else (including missing) is refused, never defaulted to HQ."""
    key = str(site or "").strip().lower()
    if key not in ("hq", "syp"):
        raise ExplorerWriteError("bad_site", "ไม่ได้ระบุสาขา (HQ / SYP) — ไม่บันทึกเพื่อป้องกันผิดสาขา")
    return key


def _engine(site: str = "hq"):
    return writer_engine_for_branch(normalize_site(site))


def bcode_exists(bcode: str) -> bool:
    """True when ``bcode`` is already in HQ ICMAS (duplicate check before create)."""
    from src.parts9_explorer.db import get_site_engine

    code = str(bcode or "").strip().upper()
    if not code:
        return False
    try:
        with get_site_engine("hq").connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT TOP 1 1 AS X FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code},
            ).first()
    except Exception as exc:
        raise ExplorerWriteError("check_failed", f"ตรวจรหัสซ้ำไม่สำเร็จ: {exc}") from exc
    return row is not None


def create_product_from_explorer(payload: dict[str, Any], *, actor: str = "") -> dict[str, Any]:
    from src.parts9_explorer import extra_numbers as extras

    from src.parts9_explorer.bcode import allocate_bcode, normalize_category

    fields = dict(payload)
    # BCODE is always generated server-side from the category; a client value is ignored.
    fields.pop("bcode", None)
    fields.pop("main", None)
    category = normalize_category(fields.get("category"))
    if not category:
        raise ExplorerWriteError("missing_category", "เลือกหมวดสินค้าก่อนสร้างสินค้า")
    fields["category"] = category
    raw_extras = fields.pop("extra_numbers", None)
    numbers: list[str] = []
    if raw_extras:
        try:
            numbers = extras.clean_numbers(
                list(raw_extras), reserved=[fields.get("pcode"), fields.get("mcode")]
            )
        except extras.ExtraNumbersError as exc:
            raise ExplorerWriteError(exc.code, exc.message) from exc
    try:
        result = create_product(fields, actor=actor, allocate_bcode=allocate_bcode)
    except HqReceiveError as exc:
        raise ExplorerWriteError(exc.code, str(exc)) from exc
    if numbers:
        try:
            result["extra_numbers"] = extras.replace_extra_numbers(
                result["bcode"], numbers, actor=actor
            )
        except Exception as exc:
            raise ExplorerWriteError(
                "extra_numbers_failed",
                f"สร้างสินค้า {result['bcode']} แล้ว แต่บันทึกเบอร์เพิ่มเติมไม่สำเร็จ: {exc}",
                extra={"bcode": result["bcode"]},
            ) from exc
    return result


def _current_part_numbers(bcode: str, site: str = "hq") -> tuple[str, str]:
    """PCODE / MCODE of ``site`` for duplicate checks when the payload omits them."""
    from src.parts9_explorer.db import get_site_engine

    try:
        with get_site_engine(site).connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT TOP 1
                      LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(PCODE,'')))) AS PCODE,
                      LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(MCODE,'')))) AS MCODE
                    FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": bcode},
            ).mappings().first()
    except Exception:
        return "", ""
    if not row:
        return "", ""
    return str(row.get("PCODE") or ""), str(row.get("MCODE") or "")


# ICMAS columns that belong to the branch the operator picked. Everything else edited in
# จัดการสินค้า (ชื่อ / เบอร์ / ราคา / หมายเหตุ / ทุน ...) is central product data: HQ only.
_SITE_ICMAS_FIELDS = ("location1", "location")


def _write_icmas(
    bcode: str, fields: dict[str, Any], *, site_key: str, actor: str
) -> dict[str, Any]:
    try:
        out = update_product(bcode, fields, actor=actor, site=site_key)
    except HqReceiveError as exc:
        raise ExplorerWriteError(exc.code, str(exc)) from exc
    logger.info(
        "parts9 explorer update site=%s bcode=%s actor=%s fields=%s",
        site_key.upper(), (bcode or "").strip().upper(), actor, sorted(fields),
    )
    return out


def _partial_error(
    code: str, reason: str, *, saved: list[str], failed: list[str], extra: dict[str, Any] | None = None
) -> ExplorerWriteError:
    message = (
        f"บันทึกสำเร็จบางส่วน — บันทึกแล้ว: {', '.join(saved)}; "
        f"ยังไม่ได้บันทึก: {', '.join(failed)} ({reason})"
    )
    return ExplorerWriteError(
        code, message, extra={"partial": True, "saved": saved, "failed": failed, **(extra or {})}
    )


def update_product_from_explorer(
    bcode: str, payload: dict[str, Any], *, site: str, actor: str = ""
) -> dict[str, Any]:
    """Save จัดการสินค้า: location goes to ``site``; every other field stays on HQ.

    Callers send only the fields that were actually edited. When the two writes hit different
    databases (SYP selected) a failure after the first one reports exactly what was saved.
    """
    from src.parts9_explorer import extra_numbers as extras

    site_key = normalize_site(site)
    fields = dict(payload)
    fields.pop("site", None)
    raw_extras = fields.pop("extra_numbers", None)
    site_fields = {k: fields.pop(k) for k in _SITE_ICMAS_FIELDS if k in fields}
    if "location1" not in site_fields and "location" in site_fields:
        site_fields["location1"] = site_fields["location"]
    site_fields.pop("location", None)
    numbers: list[str] | None = None
    if raw_extras is not None:
        pcode = fields.get("pcode")
        mcode = fields.get("mcode")
        if pcode is None or mcode is None:
            cur_p, cur_m = _current_part_numbers((bcode or "").strip().upper(), "hq")
            pcode = cur_p if pcode is None else pcode
            mcode = cur_m if mcode is None else mcode
        try:
            numbers = extras.clean_numbers(list(raw_extras), reserved=[pcode, mcode])
        except extras.ExtraNumbersError as exc:
            raise ExplorerWriteError(exc.code, exc.message) from exc

    result: dict[str, Any] = {}
    saved: list[str] = []
    if site_key == "hq":
        fields.update(site_fields)
        site_fields = {}
    if fields or (not site_fields and numbers is None):
        result = _write_icmas(bcode, fields, site_key="hq", actor=actor)
        saved.append("ข้อมูลสินค้า (HQ)")
    if site_fields:
        try:
            site_result = _write_icmas(bcode, site_fields, site_key=site_key, actor=actor)
        except ExplorerWriteError as exc:
            if not saved:
                raise
            raise _partial_error(
                exc.code, exc.message, saved=saved, failed=[f"ที่เก็บ ({site_key.upper()})"]
            ) from exc
        saved.append(f"ที่เก็บ ({site_key.upper()})")
        if result:
            result["location1"] = site_result.get("location1", "")
        else:
            result = site_result
    if numbers is not None:
        code = str(result.get("bcode") or bcode or "").strip().upper()
        try:
            result["extra_numbers"] = extras.replace_extra_numbers(code, numbers, actor=actor)
        except Exception as exc:
            reason = f"บันทึกเบอร์เพิ่มเติมไม่สำเร็จ: {exc}"
            if saved:
                raise _partial_error(
                    "extra_numbers_failed", reason, saved=saved, failed=["เบอร์เพิ่มเติม"]
                ) from exc
            raise ExplorerWriteError("extra_numbers_failed", reason) from exc
    result["site"] = site_key.upper()
    return result


def update_qtymin_from_explorer(bcode: str, qtymin: Any, *, site: str) -> dict[str, Any]:
    site_key = normalize_site(site)
    try:
        out = update_product_qtymin(bcode, qtymin, site=site_key)
    except HqPoError as exc:
        raise ExplorerWriteError(exc.code, str(exc)) from exc
    return {**out, "site": site_key.upper()}


def update_qtyget(bcode: str, qtyget: Any, *, site: str) -> dict[str, Any]:
    """Set ICMAS.QTYGET (standard order lot) on ``site``. Zero clears the lot."""
    site_key = normalize_site(site)
    _require_stamp(action="แก้ล็อตสั่งซื้อ")
    code = str(bcode or "").strip()
    if not code:
        raise ExplorerWriteError("missing_bcode", "ไม่มีรหัสสินค้า")
    value = _num(qtyget)
    if value is None or value != value:
        raise ExplorerWriteError("bad_qtyget", "ล็อตสั่งซื้อต้องเป็นตัวเลข")
    if value < 0:
        raise ExplorerWriteError("bad_qtyget", "ล็อตสั่งซื้อต้องไม่ติดลบ")
    try:
        with _engine(site_key).begin() as conn:
            result = conn.execute(
                text(
                    """
                    UPDATE dbo.ICMAS
                    SET QTYGET = :qtyget
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code, "qtyget": value},
            )
            if result.rowcount < 1:
                raise ExplorerWriteError("missing", f"ไม่พบ {code} ใน ICMAS ({site_key.upper()})")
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
    except ExplorerWriteError:
        raise
    except Exception as exc:
        hint = transfer_write_permission_hint(exc, branch=site_key, tables="ICMAS")
        if hint:
            raise ExplorerWriteError("permission_denied", hint) from exc
        raise ExplorerWriteError("icmas_update_failed", str(exc)) from exc
    return {
        "bcode": code,
        "site": site_key.upper(),
        "qtyget": value,
        "qtymin": _num(row.get("QTYMIN")) if row else None,
        "qtyoh2": _num(row.get("QTYOH2")) if row else None,
    }


def _default_waiting_qty(*, qtyget: Any, qtymin: Any, qtyoh: Any) -> float:
    lot = _num(qtyget) or 0.0
    if lot > 0:
        return lot
    minimum = _num(qtymin)
    on_hand = _num(qtyoh) or 0.0
    if minimum is not None and minimum > 0:
        gap = minimum - on_hand
        if gap > 0:
            return gap
    return 1.0


def lookup_open_waiting(bcode: str, site: str = "hq") -> dict[str, Any] | None:
    """Open รอสั่ง row of ``site`` only (ORDERED ≠ Y). ค้างรับ is ignored for edit UI."""
    code = str(bcode or "").strip()
    if not code:
        return None
    site_key = normalize_site(site)
    try:
        engine = _engine(site_key)
    except Exception:
        from src.parts9_explorer.db import get_site_engine

        engine = get_site_engine(site_key)
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    f"""
                    SELECT TOP 1
                      CONVERT(bigint, ID) AS ID,
                      QTY
                    FROM dbo.ICLOW
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                      AND {_NOT_CANCELED}
                      AND {_NOT_RECEIVED}
                      AND {_ORDERED_N}
                    ORDER BY ID DESC
                    """
                ),
                {"bcode": code},
            ).mappings().first()
    except Exception:
        return None
    if not row:
        return None
    return {"iclow_id": int(row["ID"]), "qty": _num(row.get("QTY")) or 0.0}


def _waiting_visible_on_reader(iclow_id: int, site: str = "hq") -> bool | None:
    """True when the ``site`` reader (for HQ: the one hq-po uses) sees the new รอสั่ง row.

    None when the reader cannot be checked; the write is then left as is.
    """
    try:
        from src.parts9_explorer.db import get_site_engine

        with get_site_engine(site).connect() as conn:
            row = conn.execute(
                text(
                    f"""
                    SELECT TOP 1 1 AS X
                    FROM dbo.ICLOW
                    WHERE ID = :id
                      AND {_NOT_CANCELED}
                      AND {_ORDERED_N}
                    """
                ),
                {"id": int(iclow_id)},
            ).first()
    except Exception:
        return None
    return row is not None


def put_in_waiting(bcode: str, *, site: str, qty: Any = None) -> dict[str, Any]:
    """Force-insert an ICLOW รอสั่ง row (ORDERED='N') on ``site``."""
    site_key = normalize_site(site)
    _require_stamp(action="ใส่รอสั่งซื้อ")
    code = str(bcode or "").strip()
    if not code:
        raise ExplorerWriteError("missing_bcode", "ไม่มีรหัสสินค้า")
    # One insert at a time per process: a double click must not add a second row.
    with _put_waiting_lock:
        result = _put_in_waiting_locked(code, qty, site_key)
    if _waiting_visible_on_reader(result["iclow_id"], site_key) is False:
        raise ExplorerWriteError(
            "waiting_not_visible",
            f"บันทึก {code} แล้ว (#{result['iclow_id']}) แต่อ่านกลับจากฐาน {site_key.upper()} ไม่พบ "
            "— ตรวจ PARTS9_HQ_SERVER / PARTS9_SYP_SERVER / POS_MSSQL_SERVER ให้ชี้เครื่องเดียวกับที่อ่าน",
            extra={"iclow_id": result["iclow_id"]},
        )
    return result


def _put_in_waiting_locked(code: str, qty: Any, site_key: str) -> dict[str, Any]:
    try:
        with _engine(site_key).begin() as conn:
            existing = open_iclow_id(conn, code)
            if existing is not None:
                waiting = None
                row = conn.execute(
                    text(
                        f"""
                        SELECT TOP 1 CONVERT(bigint, ID) AS ID, QTY,
                          LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) AS ORDERED
                        FROM dbo.ICLOW
                        WHERE ID = :id
                        """
                    ),
                    {"id": existing},
                ).mappings().first()
                if row:
                    waiting = {
                        "iclow_id": int(row["ID"]),
                        "qty": _num(row.get("QTY")) or 0.0,
                        "ordered": str(row.get("ORDERED") or "").strip().upper(),
                    }
                raise ExplorerWriteError(
                    "already_open",
                    f"{code} มีแถว ICLOW ค้างอยู่แล้ว (#{existing})",
                    extra={"iclow_id": existing, "waiting": waiting},
                )
            product = conn.execute(
                text(
                    """
                    SELECT TOP 1
                      QTYGET, QTYMIN, QTYOH2
                    FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code},
            ).mappings().first()
            if not product:
                raise ExplorerWriteError("missing", f"ไม่พบ {code} ใน ICMAS ({site_key.upper()})")
            asked = _num(qty)
            if asked is not None and asked > 0:
                order_qty = asked
            else:
                order_qty = _default_waiting_qty(
                    qtyget=product.get("QTYGET"),
                    qtymin=product.get("QTYMIN"),
                    qtyoh=product.get("QTYOH2"),
                )
            if order_qty <= 0:
                raise ExplorerWriteError("bad_qty", "จำนวนสั่งต้องมากกว่า 0")
            qtyoh = _num(product.get("QTYOH2")) or 0.0
            iclow_id = force_insert_waiting_iclow(
                conn, bcode=code, qty=order_qty, qtyoh=qtyoh, on=date.today()
            )
            if not iclow_id:
                raise ExplorerWriteError("insert_failed", f"ใส่รอสั่ง {code} ไม่สำเร็จ")
    except ExplorerWriteError:
        raise
    except Exception as exc:
        hint = transfer_write_permission_hint(exc, branch=site_key, tables="ICLOW")
        if hint:
            raise ExplorerWriteError("permission_denied", hint) from exc
        raise ExplorerWriteError("iclow_insert_failed", str(exc)) from exc
    return {"bcode": code, "site": site_key.upper(), "iclow_id": iclow_id, "qty": order_qty}


def update_waiting_qty(iclow_id: int, qty: Any, *, site: str) -> dict[str, Any]:
    """Update QTY on a รอสั่ง ICLOW row of ``site`` only (ICLOW ids differ per branch DB)."""
    site_key = normalize_site(site)
    _require_stamp(action="แก้จำนวนรอสั่ง")
    try:
        row_id = int(iclow_id)
    except (TypeError, ValueError) as exc:
        raise ExplorerWriteError("missing", "ไม่มี ICLOW id") from exc
    value = _num(qty)
    if value is None or value != value or value <= 0:
        raise ExplorerWriteError("bad_qty", "จำนวนสั่งต้องมากกว่า 0")
    try:
        with _engine(site_key).begin() as conn:
            row = conn.execute(
                text(
                    f"""
                    SELECT TOP 1
                      CONVERT(bigint, ID) AS ID,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE,
                      QTY, PRICE,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) AS ORDERED,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) AS RECEIVED,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED
                    FROM dbo.ICLOW
                    WHERE ID = :id
                    """
                ),
                {"id": row_id},
            ).mappings().first()
            if not row:
                raise ExplorerWriteError("missing", f"ไม่พบ ICLOW {row_id} ({site_key.upper()})")
            if str(row.get("CANCELED") or "").strip().upper() == "Y":
                raise ExplorerWriteError("canceled", "แถวนี้ถูกยกเลิกแล้ว")
            if str(row.get("RECEIVED") or "").strip().upper() == "Y":
                raise ExplorerWriteError("already_received", "แถวนี้รับแล้ว")
            if str(row.get("ORDERED") or "").strip().upper() == "Y":
                raise ExplorerWriteError("already_ordered", "แถวนี้สั่งแล้ว — แก้จำนวนที่หน้า hq-po")
            price = _num(row.get("PRICE"))
            amount = (price * value) if price is not None else None
            result = conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICLOW
                    SET QTY = :qty, AMOUNT = :amount
                    WHERE ID = :id
                      AND {_NOT_CANCELED}
                      AND {_NOT_RECEIVED}
                      AND {_ORDERED_N}
                    """
                ),
                {"id": row_id, "qty": value, "amount": amount},
            )
            if result.rowcount < 1:
                raise ExplorerWriteError("update_failed", "อัปเดตจำนวนไม่สำเร็จ")
    except ExplorerWriteError:
        raise
    except Exception as exc:
        hint = transfer_write_permission_hint(exc, branch=site_key, tables="ICLOW")
        if hint:
            raise ExplorerWriteError("permission_denied", hint) from exc
        raise ExplorerWriteError("iclow_update_failed", str(exc)) from exc
    return {
        "iclow_id": row_id,
        "site": site_key.upper(),
        "bcode": str(row.get("BCODE") or "").strip(),
        "qty": value,
    }


def upload_product_image_bytes(
    bcode: str, image_bytes: bytes, *, content_type: str | None = None
) -> dict[str, Any]:
    from src.handlers.image import (
        MAX_PRODUCT_IMAGES,
        build_public_storage_url,
        list_product_images,
        upload_product_image,
        SUPABASE_IMAGE_BUCKET,
    )

    code = str(bcode or "").strip()
    if not code:
        raise ExplorerWriteError("missing_bcode", "ไม่มีรหัสสินค้า")
    if not image_bytes:
        raise ExplorerWriteError("empty_image", "ไม่มีไฟล์รูป")
    try:
        result = upload_product_image(code, image_bytes, content_type=content_type)
    except ValueError as exc:
        raise ExplorerWriteError("image_error", str(exc)) from exc
    except Exception as exc:
        raise ExplorerWriteError("upload_failed", f"อัปโหลดรูปไม่สำเร็จ: {exc}") from exc
    paths = list_product_images(code, max_images=MAX_PRODUCT_IMAGES)
    photos = [
        build_public_storage_url(SUPABASE_IMAGE_BUCKET, path, version=str(int(date.today().toordinal())))
        for path in paths
    ]
    return {**result, "photos": photos, "paths": paths}


def delete_product_image(bcode: str, *, path: str | None = None, slot: int | None = None) -> dict[str, Any]:
    from src.handlers.image import (
        MAX_PRODUCT_IMAGES,
        SUPABASE_IMAGE_BUCKET,
        build_public_storage_url,
        expected_product_image_paths,
        list_product_images,
        supabase,
    )

    code = str(bcode or "").strip()
    if not code:
        raise ExplorerWriteError("missing_bcode", "ไม่มีรหัสสินค้า")
    target = (path or "").strip()
    if not target and slot is not None:
        try:
            slot_n = int(slot)
        except (TypeError, ValueError) as exc:
            raise ExplorerWriteError("bad_slot", "ช่องรูปไม่ถูกต้อง") from exc
        expected = expected_product_image_paths(code)
        if slot_n < 1 or slot_n > len(expected):
            raise ExplorerWriteError("bad_slot", "ช่องรูปไม่ถูกต้อง")
        target = expected[slot_n - 1]
    if not target:
        raise ExplorerWriteError("missing_path", "ระบุ path หรือ slot ของรูป")
    # Safety: only delete under this product folder.
    expected_set = set(expected_product_image_paths(code))
    if target not in expected_set:
        raise ExplorerWriteError("bad_path", "path รูปไม่ตรงกับรหัสสินค้านี้")
    try:
        supabase.storage.from_(SUPABASE_IMAGE_BUCKET).remove([target])
    except Exception as exc:
        raise ExplorerWriteError("delete_failed", f"ลบรูปไม่สำเร็จ: {exc}") from exc
    paths = list_product_images(code, max_images=MAX_PRODUCT_IMAGES)
    photos = [
        build_public_storage_url(SUPABASE_IMAGE_BUCKET, p, version=str(int(date.today().toordinal())))
        for p in paths
    ]
    return {"bcode": code, "deleted": target, "photos": photos, "paths": paths}


_TX_TABLES = ("SIDET", "PIDET", "PODET", "ICLOW")
_STOCK_EPS = 1e-9


def _count_bcode_rows(conn, table: str, bcode: str) -> int:
    row = conn.execute(
        text(
            f"""
            SELECT COUNT_BIG(*) AS N
            FROM dbo.{table}
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
            """
        ),
        {"bcode": bcode},
    ).mappings().first()
    return int((row or {}).get("N") or 0)


def probe_product_delete(bcode: str) -> dict[str, Any]:
    """Read-only HQ+SYP check: exists, stock, and transaction history for a BCODE."""
    from src.parts9_explorer.db import get_site_engine

    code = str(bcode or "").strip().upper()
    if not code:
        raise ExplorerWriteError("missing_bcode", "ไม่มีรหัสสินค้า")

    sites: dict[str, Any] = {}
    blockers: list[str] = []
    for site_key in ("hq", "syp"):
        label = site_key.upper()
        try:
            with get_site_engine(site_key).connect() as conn:
                row = conn.execute(
                    text(
                        """
                        SELECT TOP 1
                          LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE,
                          CONVERT(float, COALESCE(QTYOH2, 0)) AS QTYOH2,
                          LTRIM(RTRIM(CONVERT(nvarchar(120), COALESCE(DESCR, '')))) AS DESCR
                        FROM dbo.ICMAS
                        WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                        """
                    ),
                    {"bcode": code},
                ).mappings().first()
                exists = row is not None
                qtyoh2 = float((row or {}).get("QTYOH2") or 0) if exists else 0.0
                descr = str((row or {}).get("DESCR") or "") if exists else ""
                tx: dict[str, int] = {}
                for table in _TX_TABLES:
                    try:
                        tx[table.lower()] = _count_bcode_rows(conn, table, code)
                    except Exception as exc:
                        raise ExplorerWriteError(
                            "check_failed",
                            f"ตรวจประวัติ {table} ที่ {label} ไม่สำเร็จ: {exc}",
                        ) from exc
        except ExplorerWriteError:
            raise
        except Exception as exc:
            raise ExplorerWriteError(
                "check_failed",
                f"ตรวจสาขา {label} ไม่สำเร็จ — ยังไม่ลบ: {exc}",
            ) from exc

        has_stock = abs(qtyoh2) > _STOCK_EPS
        has_tx = any(n > 0 for n in tx.values())
        site_info = {
            "exists": exists,
            "descr": descr,
            "qtyoh2": qtyoh2,
            "has_stock": has_stock,
            "transactions": tx,
            "has_transactions": has_tx,
        }
        sites[site_key] = site_info
        if has_stock:
            blockers.append(f"{label} มีสต็อก {qtyoh2:g}")
        if has_tx:
            parts = [f"{name.upper()}={n}" for name, n in tx.items() if n > 0]
            blockers.append(f"{label} มีประวัติธุรกรรม ({', '.join(parts)})")

    exists_any = any(sites[s]["exists"] for s in ("hq", "syp"))
    if not exists_any:
        blockers.append(f"ไม่พบรหัส {code} ใน ICMAS ของ HQ และ SYP")
    can_delete = exists_any and not blockers
    return {
        "bcode": code,
        "sites": sites,
        "blockers": blockers,
        "can_delete": can_delete,
    }


def _require_product_write(*, action: str) -> None:
    from src.hq_receive.config import get_hq_receive_settings

    if not get_hq_receive_settings().write_enabled:
        raise ExplorerWriteError(
            "write_disabled",
            f"ยังไม่เปิด HQ_RECEIVE_PIMAS_WRITE_ENABLED จึงยังไม่{action}",
        )


def _delete_icmas_row(site_key: str, bcode: str) -> bool:
    """Delete one ICMAS row on ``site_key``. Returns True when a row was removed."""
    engine = writer_engine_for_branch(site_key)
    try:
        with engine.begin() as conn:
            result = conn.execute(
                text(
                    """
                    DELETE FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": bcode},
            )
            return int(result.rowcount or 0) > 0
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(exc, branch=site_key, tables="ICMAS")
        if hint:
            raise ExplorerWriteError(
                "permission_denied",
                hint + " — ต้อง GRANT DELETE ON dbo.ICMAS ให้ python_writer (HQ และ SYP)",
            ) from exc
        raise ExplorerWriteError("sql_error", f"{site_key.upper()}: {exc}") from exc


def _cleanup_shared_product_data(bcode: str, *, actor: str) -> dict[str, Any]:
    """Best-effort Supabase cleanup after ICMAS rows are gone."""
    from src.parts9_explorer import extra_numbers as extras

    cleaned: dict[str, Any] = {"extra_numbers": False, "photos": [], "substitute": False}
    try:
        extras.replace_extra_numbers(bcode, [], actor=actor)
        cleaned["extra_numbers"] = True
    except Exception as exc:
        logger.warning("delete product %s: extra_numbers cleanup failed: %s", bcode, exc)

    try:
        from src.handlers.image import (
            SUPABASE_IMAGE_BUCKET,
            expected_product_image_paths,
            list_product_images,
            supabase,
        )

        paths = list_product_images(bcode) or []
        allowed = set(expected_product_image_paths(bcode))
        targets = [p for p in paths if p in allowed]
        if targets:
            supabase.storage.from_(SUPABASE_IMAGE_BUCKET).remove(targets)
            cleaned["photos"] = targets
    except Exception as exc:
        logger.warning("delete product %s: photo cleanup failed: %s", bcode, exc)

    try:
        from src.substitutes import db as sub_db

        client = sub_db.get_substitutes_supabase_client()
        group = sub_db.get_by_bcode(client, bcode)
        if group and group.get("group_id"):
            sub_db.remove_member(client, str(group["group_id"]), bcode)
            cleaned["substitute"] = True
    except Exception as exc:
        logger.warning("delete product %s: substitute cleanup failed: %s", bcode, exc)

    return cleaned


def delete_product_from_explorer(bcode: str, *, actor: str = "") -> dict[str, Any]:
    """Delete a wrong BCODE from HQ and SYP ICMAS after stock/history checks pass."""
    _require_product_write(action="ลบรหัสสินค้า")
    probe = probe_product_delete(bcode)
    code = probe["bcode"]
    if not probe["can_delete"]:
        raise ExplorerWriteError(
            "delete_blocked",
            "ลบรหัสไม่ได้: " + "; ".join(probe["blockers"]),
            extra={"bcode": code, "blockers": probe["blockers"], "sites": probe["sites"]},
        )

    deleted_sites: list[str] = []
    failed: list[str] = []
    last_err: ExplorerWriteError | None = None
    for site_key in ("hq", "syp"):
        if not probe["sites"][site_key]["exists"]:
            continue
        try:
            if _delete_icmas_row(site_key, code):
                deleted_sites.append(site_key)
        except ExplorerWriteError as exc:
            failed.append(site_key.upper())
            last_err = exc
            break

    if failed and deleted_sites:
        raise ExplorerWriteError(
            "partial_delete",
            f"ลบสำเร็จบางส่วน — ลบแล้ว: {', '.join(s.upper() for s in deleted_sites)}; "
            f"ยังไม่ได้ลบ: {', '.join(failed)} ({last_err.message if last_err else ''})",
            extra={
                "partial": True,
                "deleted_sites": deleted_sites,
                "failed": failed,
                "bcode": code,
            },
        )
    if failed and last_err:
        raise last_err
    if not deleted_sites:
        raise ExplorerWriteError("not_found", f"ไม่พบรหัส {code} ให้ลบ")

    cleaned = _cleanup_shared_product_data(code, actor=actor)
    logger.info(
        "parts9 explorer delete bcode=%s actor=%s sites=%s",
        code, actor, deleted_sites,
    )
    return {
        "bcode": code,
        "deleted_sites": deleted_sites,
        "cleanup": cleaned,
        "ok": True,
    }

