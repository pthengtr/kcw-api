"""Create / update HQ ICMAS product rows from the receive screen."""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError
from src.transfer.writers._engine import (
    transfer_write_permission_hint,
    writer_engine_for_branch,
)


def _main_from_bcode(bcode: str) -> int | None:
    digits = "".join(ch for ch in bcode if ch.isdigit())
    if len(digits) >= 2:
        try:
            return int(digits[:2])
        except ValueError:
            return None
    return None


def _clip(value: Any, n: int) -> str | None:
    text_value = str(value or "").strip()
    if not text_value:
        return None
    return text_value[:n]


def _require_write(*, action: str = "บันทึกรหัสสินค้า") -> None:
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        raise HqReceiveError(
            "write_disabled",
            f"ยังไม่เปิด HQ_RECEIVE_PIMAS_WRITE_ENABLED จึงยังไม่{action}",
        )


def _parse_money(raw: Any) -> float:
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


# ICMAS.SIZE1–3 hold at most 5 characters.
_SIZE_MAX = 5


def _size_value(raw: Any) -> str:
    """SIZE1–3 text. Too long is refused: a truncated size would be a wrong size."""
    value = str(raw or "").strip()
    if len(value) > _SIZE_MAX:
        raise HqReceiveError("size_too_long", f"ขนาด {value} ยาวเกิน {_SIZE_MAX} ตัวอักษร")
    return value


def create_product(
    payload: dict[str, Any],
    *,
    actor: str = "",
    allocate_bcode: Callable[[Any, Any], str] | None = None,
) -> dict[str, Any]:
    """Insert a new HQ ICMAS row.

    By default the operator supplies the BCODE (manual numbering, hq-receive). With
    ``allocate_bcode(conn, category)`` the code is generated inside the insert transaction
    from ``payload["category"]`` and MAIN is set to that category.
    """
    _require_write(action="สร้างรหัสสินค้า")

    bcode = str(payload.get("bcode") or "").strip().upper()
    descr = str(payload.get("descr") or "").strip()
    ui = str(payload.get("ui") or payload.get("ui1") or "ชิ้น").strip() or "ชิ้น"
    vendor = str(payload.get("vendor") or payload.get("vendor_acctno") or "").strip().upper()
    brand = str(payload.get("brand") or "").strip()
    model = str(payload.get("model") or "").strip()
    pcode = str(payload.get("pcode") or "").strip()
    mcode = str(payload.get("mcode") or "").strip()
    location1 = str(payload.get("location1") or payload.get("location") or "").strip()
    code1 = str(payload.get("code1") or "").strip().upper()
    sizes = {f"size{slot}": _size_value(payload.get(f"size{slot}")) for slot in range(1, 4)}
    cost = _parse_money(payload.get("cost") or payload.get("costlast") or payload.get("ค่า"))
    price1 = _parse_money(payload.get("price1") or payload.get("price") or payload.get("ราคา"))
    qtymin = _parse_money(payload.get("qtymin") or 0)
    # Optional extras: PRICE2–PRICE5 and the ntext REMARKS note (blank → NULL).
    extra_prices: dict[str, float | None] = {}
    for slot in range(2, 6):
        value = _parse_money(payload.get(f"price{slot}"))
        extra_prices[f"price{slot}"] = value if value > 0 else None
    remarks = str(payload.get("remarks") or "").strip()[:4000] or None

    if allocate_bcode is None:
        if not bcode:
            raise HqReceiveError("missing_bcode", "กรอกรหัสสินค้า")
        if len(bcode) > 20:
            raise HqReceiveError("bcode_too_long", "รหัสสินค้ายาวเกิน 20 ตัวอักษร")
    if not descr:
        raise HqReceiveError("missing_descr", "กรอกชื่อสินค้า")
    if len(descr) > 60:
        descr = descr[:60]
    if code1 and len(code1) > 1:
        # CODE1 is a single-letter control code (I/C/O/…).
        code1 = code1[:1]

    category = payload.get("category")
    main = payload.get("main")
    if allocate_bcode is not None:
        try:
            main = int(str(category).strip())
        except (TypeError, ValueError) as exc:
            raise HqReceiveError("missing_category", "เลือกหมวดสินค้าก่อนสร้างสินค้า") from exc
    elif main is None or main == "":
        main = _main_from_bcode(bcode)
    else:
        try:
            main = int(main)
        except (TypeError, ValueError) as exc:
            raise HqReceiveError("bad_main", "หมวด MAIN ไม่ถูกต้อง") from exc

    engine = writer_engine_for_branch("hq")
    try:
        with engine.begin() as conn:
            if allocate_bcode is not None:
                bcode = allocate_bcode(conn, category)
            exists = conn.execute(
                text(
                    """
                    SELECT TOP 1 LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE
                    FROM dbo.ICMAS WITH (UPDLOCK, HOLDLOCK)
                    WHERE LTRIM(RTRIM(BCODE)) = :bcode
                    """
                ),
                {"bcode": bcode},
            ).mappings().first()
            if exists:
                raise HqReceiveError("bcode_exists", f"รหัส {bcode} มีในระบบแล้ว")

            conn.execute(
                text(
                    """
                    INSERT INTO dbo.ICMAS (
                      JOURMODE, BCODE, XCODE, DESCR, UI1, UI2, VENDOR, BRAND, MODEL,
                      PCODE, MCODE, OEM, LOCATION1, LOCATION2, STOCKNO,
                      CODE1, CODE2, CODE4, SIZE1, SIZE2, SIZE3,
                      MAIN, COSTLAST, COSTNET, PRICE1,
                      PRICE2, PRICE3, PRICE4, PRICE5, REMARKS,
                      QTYOH2, QTYOH1, QTYBEG2, QTYBEG1, QTYMIN, QTYGET, QTYMAX, QTYPUT,
                      MTP2, STATUS, CANCELED, ISVAT, SERIAL, MIX, EXMPT, DATEUPDATE
                    ) VALUES (
                      '1', :bcode, '', :descr, :ui1, '', :vendor, :brand, :model,
                      :pcode, :mcode, 'N', :location1, '', '',
                      :code1, '', 'K', :size1, :size2, :size3,
                      :main, :costlast, :costnet, :price1,
                      :price2, :price3, :price4, :price5, :remarks,
                      0, 0, 0, 0, :qtymin, 0, 0, 0,
                      0, 1, 'N', 'N', 'N', 'N', 'N', CAST(CAST(GETDATE() AS date) AS smalldatetime)
                    )
                    """
                ),
                {
                    "bcode": bcode,
                    "descr": descr,
                    "ui1": ui[:10],
                    "vendor": (vendor or None) and vendor[:10],
                    "brand": _clip(brand, 25) or "",
                    "model": _clip(model, 25) or "",
                    "pcode": _clip(pcode, 15) or "",
                    "mcode": _clip(mcode, 15) or "",
                    "location1": _clip(location1, 10) or "",
                    "code1": _clip(code1, 1) or "",
                    **sizes,
                    "main": main,
                    "costlast": cost if cost > 0 else None,
                    "costnet": cost if cost > 0 else None,
                    "price1": price1 if price1 > 0 else None,
                    "qtymin": qtymin,
                    "remarks": remarks,
                    **extra_prices,
                },
            )
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(exc, branch="hq", tables="ICMAS")
        if hint:
            raise HqReceiveError(
                "permission_denied",
                hint + " — ต้อง GRANT INSERT ON dbo.ICMAS ให้ python_writer",
            ) from exc
        raise HqReceiveError("sql_error", str(exc)) from exc

    return {
        "bcode": bcode,
        "descr": descr,
        "ui": ui[:10],
        "vendor": vendor,
        "brand": brand,
        "model": model,
        "pcode": pcode,
        "mcode": mcode,
        "location1": location1,
        "code1": code1,
        **sizes,
        "cost": cost,
        "costlast": cost,
        "price1": price1,
        **extra_prices,
        "remarks": remarks or "",
        "main": main,
        "created_by": (actor or "")[:80],
    }


def update_product(
    bcode: str, payload: dict[str, Any], *, actor: str = "", site: str = "hq"
) -> dict[str, Any]:
    """Update identity fields on an existing ICMAS row of ``site`` (``hq`` default, or ``syp``)."""
    _require_write(action="แก้รหัสสินค้า")

    code = str(bcode or payload.get("bcode") or "").strip().upper()
    if not code:
        raise HqReceiveError("missing_bcode", "ไม่มีรหัสสินค้า")

    descr = payload.get("descr")
    brand = payload.get("brand")
    model = payload.get("model")
    pcode = payload.get("pcode")
    mcode = payload.get("mcode")
    location1 = payload.get("location1", payload.get("location"))
    code1 = payload.get("code1")
    price_raw = payload.get("price1", payload.get("price"))
    cost_raw = payload.get("cost", payload.get("costlast"))

    sets: list[str] = []
    params: dict[str, Any] = {"bcode": code}

    if descr is not None:
        text_descr = str(descr).strip()
        if not text_descr:
            raise HqReceiveError("missing_descr", "กรอกชื่อสินค้า")
        sets.append("DESCR = :descr")
        params["descr"] = text_descr[:60]
    if brand is not None:
        sets.append("BRAND = :brand")
        params["brand"] = _clip(brand, 25)
    if model is not None:
        sets.append("MODEL = :model")
        params["model"] = _clip(model, 25)
    if pcode is not None:
        sets.append("PCODE = :pcode")
        params["pcode"] = _clip(pcode, 15)
    if mcode is not None:
        sets.append("MCODE = :mcode")
        params["mcode"] = _clip(mcode, 15)
    if location1 is not None:
        sets.append("LOCATION1 = :location1")
        params["location1"] = _clip(location1, 10)
    if code1 is not None:
        c1 = str(code1 or "").strip().upper()[:1] or None
        sets.append("CODE1 = :code1")
        params["code1"] = c1
    # SIZE1–3: only the keys that were sent; "" clears the slot.
    for slot in range(1, 4):
        key = f"size{slot}"
        if payload.get(key) is not None:
            sets.append(f"SIZE{slot} = :{key}")
            params[key] = _size_value(payload[key])
    if price_raw is not None and str(price_raw).strip() != "":
        price1 = _parse_money(price_raw)
        sets.append("PRICE1 = :price1")
        params["price1"] = price1 if price1 > 0 else None
    # PRICE2–PRICE5: an explicit key (even null / "") clears the slot; absent keys are untouched.
    for slot in range(2, 6):
        key = f"price{slot}"
        if key not in payload:
            continue
        raw = payload.get(key)
        value = _parse_money(raw) if raw is not None and str(raw).strip() != "" else 0.0
        sets.append(f"PRICE{slot} = :{key}")
        params[key] = value if value > 0 else None
    if payload.get("remarks") is not None:
        # ICMAS.REMARKS is ntext; blank clears it.
        remarks = str(payload.get("remarks") or "").strip()
        sets.append("REMARKS = :remarks")
        params["remarks"] = remarks[:4000] or None
    if cost_raw is not None and str(cost_raw).strip() != "":
        cost = _parse_money(cost_raw)
        sets.append("COSTLAST = :costlast")
        sets.append("COSTNET = :costnet")
        params["costlast"] = cost if cost > 0 else None
        params["costnet"] = cost if cost > 0 else None

    if not sets:
        raise HqReceiveError("nothing_to_update", "ไม่มีฟิลด์ที่ต้องการแก้")

    # Never fall back to HQ for an unknown site: that is how SYP edits landed on HQ.
    site_key = str(site or "").strip().lower()
    if site_key not in ("hq", "syp"):
        raise HqReceiveError("bad_site", "สาขาไม่ถูกต้อง (ต้องเป็น HQ หรือ SYP)")
    engine = writer_engine_for_branch(site_key)
    try:
        with engine.begin() as conn:
            result = conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICMAS
                    SET {", ".join(sets)}
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                params,
            )
            if result.rowcount < 1:
                raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {code} ใน ICMAS ({site_key.upper()})")
            row = conn.execute(
                text(
                    """
                    SELECT TOP 1
                      LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE,
                      LTRIM(RTRIM(CONVERT(nvarchar(400), COALESCE(DESCR,'')))) AS DESCR,
                      LTRIM(RTRIM(CONVERT(nvarchar(200), COALESCE(BRAND,'')))) AS BRAND,
                      LTRIM(RTRIM(CONVERT(nvarchar(200), COALESCE(MODEL,'')))) AS MODEL,
                      LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(PCODE,'')))) AS PCODE,
                      LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(MCODE,'')))) AS MCODE,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(LOCATION1,'')))) AS LOCATION1,
                      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CODE1,'')))) AS CODE1,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(SIZE1,'')))) AS SIZE1,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(SIZE2,'')))) AS SIZE2,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(SIZE3,'')))) AS SIZE3,
                      PRICE1, PRICE2, PRICE3, PRICE4, PRICE5, COSTLAST, COSTNET,
                      LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(UI1,'')))) AS UI1,
                      CONVERT(nvarchar(4000), COALESCE(CONVERT(nvarchar(4000), REMARKS), N'')) AS REMARKS
                    FROM dbo.ICMAS
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
                    """
                ),
                {"bcode": code},
            ).mappings().first()
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(exc, branch=site_key, tables="ICMAS")
        if hint:
            raise HqReceiveError(
                "permission_denied",
                hint + " — ต้อง GRANT UPDATE ON dbo.ICMAS ให้ python_writer",
            ) from exc
        raise HqReceiveError("sql_error", str(exc)) from exc

    product = row or {}
    costlast = float(product.get("COSTLAST") or 0) or 0.0
    costnet = float(product.get("COSTNET") or 0) or 0.0
    return {
        "bcode": str(product.get("BCODE") or code).strip(),
        "descr": str(product.get("DESCR") or "").strip(),
        "brand": str(product.get("BRAND") or "").strip(),
        "model": str(product.get("MODEL") or "").strip(),
        "pcode": str(product.get("PCODE") or "").strip(),
        "mcode": str(product.get("MCODE") or "").strip(),
        "location1": str(product.get("LOCATION1") or "").strip(),
        "code1": str(product.get("CODE1") or "").strip(),
        "size1": str(product.get("SIZE1") or "").strip(),
        "size2": str(product.get("SIZE2") or "").strip(),
        "size3": str(product.get("SIZE3") or "").strip(),
        "price1": product.get("PRICE1"),
        "price2": product.get("PRICE2"),
        "price3": product.get("PRICE3"),
        "price4": product.get("PRICE4"),
        "price5": product.get("PRICE5"),
        "remarks": str(product.get("REMARKS") or "").strip(),
        "cost": costlast if costlast > 0 else costnet,
        "costlast": costlast if costlast > 0 else None,
        "ui": str(product.get("UI1") or "").strip(),
        "updated_by": (actor or "")[:80],
        "site": site_key.upper(),
    }
