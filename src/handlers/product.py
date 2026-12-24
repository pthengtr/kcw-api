"""LINE chatbot product search against live PARTS9 ICMAS (HQ + SYP)."""

from __future__ import annotations

import base64
import json
import re
from typing import Any

from src.parts9_explorer.search import exact_bcode_candidate, search_products

PRODUCT_SEARCH_PAGE_SIZE = 5
PRODUCT_SEARCH_FETCH_CAP = 50
PRODUCT_SEARCH_NEXT_PREFIX = "product_search_next:"
LINE_POSTBACK_DATA_MAX_LENGTH = 300

_SCAN_COMMANDS = {
    "สแกน",
    "สแกนสินค้า",
    "สแกนบาร์โค้ด",
    "scan",
    "scan barcode",
}


def _safe_text(value, default: str = "") -> str:
    if value is None:
        return default
    s = str(value).strip()
    if not s or s.lower() == "nan":
        return default
    return s


def _fmt_price(value) -> str:
    try:
        if value is None or str(value).strip() in {"", "nan"}:
            return "-"
        n = float(str(value).replace(",", ""))
        if n == 0:
            return "-"
        return f"{n:,.0f}"
    except Exception:
        return _safe_text(value, "-")


def _fmt_qty(value) -> str:
    try:
        if value is None or str(value).strip() in {"", "nan"}:
            return "0"
        return f"{round(float(str(value).replace(',', ''))):,.0f}"
    except Exception:
        return _safe_text(value, "0")


def is_retired_scan_command(text: str) -> bool:
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    return t in _SCAN_COMMANDS


def retired_scan_reply() -> dict:
    return {
        "type": "text",
        "text": (
            "สแกนด้วยกล้องในแชทยังไม่เปิดใช้ครับ\n"
            "พิมพ์รหัสสินค้าเพื่อค้นหา หรือพิมพ์ ค้นหา เพื่อเปิด PARTS9"
        ),
    }


def _search_live_products(query: str) -> tuple[list[dict[str, Any]], str | None]:
    """Search HQ PARTS9, then add SYP-only hits. Exact BCODE skips LIKE search."""
    needle = (query or "").strip()
    if not needle:
        return [], None

    hq_hits, hq_err = search_products(
        needle,
        site="hq",
        include_skip=True,
        shop_only=True,
        limit=PRODUCT_SEARCH_FETCH_CAP,
    )
    exact = exact_bcode_candidate(needle)
    if hq_err and not hq_hits:
        # HQ is the catalog master; still try SYP-only rows if HQ SQL is down.
        syp_hits, syp_err = search_products(
            needle,
            site="syp",
            include_skip=True,
            shop_only=True,
            limit=PRODUCT_SEARCH_FETCH_CAP,
        )
        if syp_hits:
            return syp_hits, None
        return [], hq_err or syp_err

    hits = list(hq_hits or [])
    if exact and hits:
        return hits, None

    seen = {str(p.get("bcode") or "").strip() for p in hits}
    if len(hits) < PRODUCT_SEARCH_FETCH_CAP:
        syp_hits, _syp_err = search_products(
            needle,
            site="syp",
            include_skip=True,
            shop_only=True,
            limit=PRODUCT_SEARCH_FETCH_CAP,
        )
        for product in syp_hits or []:
            code = str(product.get("bcode") or "").strip()
            if not code or code in seen:
                continue
            hits.append(product)
            seen.add(code)
            if len(hits) >= PRODUCT_SEARCH_FETCH_CAP:
                break
    return hits, None


def _page(hits: list[dict[str, Any]], *, limit: int, offset: int) -> dict[str, Any]:
    limit = max(int(limit or 0), 1)
    offset = max(int(offset or 0), 0)
    total = len(hits)
    page = hits[offset : offset + limit]
    return {
        "items": page,
        "total": total,
        "limit": limit,
        "offset": offset,
        "capped": total >= PRODUCT_SEARCH_FETCH_CAP,
    }


def format_product_answer(result: dict, *, can_see_cost: bool = False) -> str:
    items = result.get("items") or []
    total = int(result.get("total", 0) or 0)
    offset = max(int(result.get("offset", 0) or 0), 0)
    limit = max(int(result.get("limit", PRODUCT_SEARCH_PAGE_SIZE) or 0), 1)
    capped = bool(result.get("capped"))

    if not items:
        return "ไม่พบสินค้า"

    lines: list[str] = []
    for i, product in enumerate(items, start=offset + 1):
        bcode = _safe_text(product.get("bcode"), "-")
        descr = _safe_text(product.get("descr"))
        brand = _safe_text(product.get("brand"))
        model = _safe_text(product.get("model"))
        detail_parts = [x for x in [descr, brand, model] if x]
        product_detail = " | ".join(detail_parts) if detail_parts else "-"

        pcode = _safe_text(product.get("pcode"))
        mcode = _safe_text(product.get("mcode"))
        code_lines = ""
        if pcode:
            code_lines += f" เบอร์แท้: {pcode}\n"
        if mcode:
            code_lines += f" เบอร์โรงงาน: {mcode}\n"

        code1 = _safe_text(product.get("code1")).upper()
        code1_label = _safe_text(product.get("code1_label"))
        code1_line = ""
        if code1:
            code1_line = (
                f" รหัสคุม: {code1} ({code1_label})\n" if code1_label else f" รหัสคุม: {code1}\n"
            )
        size_display = _safe_text(product.get("size_display"))
        size_line = f" ขนาด: {size_display}\n" if size_display else ""

        prices = product.get("prices") or {}
        ui1 = _safe_text(product.get("ui1"))
        ui2 = _safe_text(product.get("ui2"))
        p1 = _fmt_price(prices.get("PRICE1"))
        p2 = _fmt_price(prices.get("PRICE2"))
        p3 = _fmt_price(prices.get("PRICE3"))
        if ui1:
            price_ui1_line = f"ราคา/{ui1}: ({p1}/{p2}/{p3})"
        else:
            price_ui1_line = f"ราคา: ({p1}/{p2}/{p3})"
        pricem1 = _fmt_price(prices.get("PRICEM1"))
        if ui2 and pricem1 != "-":
            price_ui2_line = f"ราคา/{ui2}: {pricem1}"
        else:
            price_ui2_line = "ราคา/หน่วยใหญ่: -"

        cost_line = ""
        if can_see_cost:
            cost_line = f" ทุน: {_fmt_price(product.get('costlast'))}\n"

        loc_hq = _safe_text(product.get("location_hq"))
        loc_syp = _safe_text(product.get("location_syp"))
        qty_hq = _fmt_qty(product.get("qtyoh2_hq"))
        qty_syp = _fmt_qty(product.get("qtyoh2_syp"))

        lines.append(
            f"{i}.\n"
            f" รหัสสินค้า: {bcode}\n"
            f" ชื่อ: {product_detail}\n"
            f"{code_lines}"
            f"{code1_line}"
            f"{size_line}"
            f" {price_ui1_line}\n"
            f" {price_ui2_line}\n"
            f"{cost_line}"
            f" สนญ: {qty_hq}" + (f" | {loc_hq}" if loc_hq else "") + "\n"
            f" สาขา: {qty_syp}" + (f" | {loc_syp}" if loc_syp else "")
        )

    shown = len(items)
    shown_start = offset + 1
    shown_end = offset + shown
    total_label = f"{total:,.0f}+" if capped else f"{total:,.0f}"
    if total > shown_end or (capped and shown_end >= total and offset == 0 and total >= PRODUCT_SEARCH_FETCH_CAP):
        if offset:
            shown_label = f"แสดงรายการ {shown_start:,.0f}-{shown_end:,.0f}"
        else:
            shown_label = f"แสดง {shown:,.0f} รายการแรก"
        page_hint = (
            f"กดปุ่ม \"ก่อนหน้า {limit}\" หรือ \"ถัดไป {limit}\" เพื่อเลื่อนผลลัพธ์"
            if offset
            else f"กดปุ่ม \"ถัดไป {limit}\" เพื่อดูรายการถัดไป"
        )
        extra = " หรือเปิด ค้นหา PARTS9" if capped else ""
        lines.append(
            f"\nพบทั้งหมด {total_label} รายการ "
            f"({shown_label})\n"
            f"{page_hint} "
            f"หรือเพิ่มคำค้น เช่น ยี่ห้อ รุ่น หรือรหัสสินค้า{extra}"
        )
    elif offset:
        lines.append(
            f"\nพบทั้งหมด {total_label} รายการ "
            f"(แสดงรายการ {shown_start:,.0f}-{shown_end:,.0f})\n"
            f"ถึงรายการสุดท้ายแล้ว กดปุ่ม \"ก่อนหน้า {limit}\" เพื่อย้อนกลับ"
        )

    return "\n\n".join(lines)


def _extract_single_bcode(result: dict) -> str | None:
    if int(result.get("total", 0) or 0) != 1:
        return None
    items = result.get("items") or []
    if len(items) != 1:
        return None
    return _safe_text(items[0].get("bcode")) or None


def build_product_quick_reply(bcode: str) -> dict:
    return {
        "items": [
            {
                "type": "action",
                "action": {
                    "type": "message",
                    "label": "ซื้อ-ขาย ล่าสุด",
                    "text": f"เช็ค {bcode}",
                },
            },
            {
                "type": "action",
                "action": {
                    "type": "message",
                    "label": "จัดการรูป",
                    "text": f"รูป {bcode}",
                },
            },
        ]
    }


def _qr_pick_bcode_action(bcode: str) -> dict:
    safe_bcode = _safe_text(bcode, "")
    label = safe_bcode[:20] if safe_bcode else "เลือกสินค้า"
    return {
        "type": "action",
        "action": {
            "type": "message",
            "label": label,
            "text": safe_bcode,
        },
    }


def _encode_next_search_data(query: str, next_offset: int, limit: int) -> str | None:
    payload = {
        "q": str(query or "").strip(),
        "o": max(int(next_offset or 0), 0),
        "l": max(int(limit or 0), 1),
    }
    encoded = (
        base64.urlsafe_b64encode(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        .decode("ascii")
        .rstrip("=")
    )
    data = f"{PRODUCT_SEARCH_NEXT_PREFIX}{encoded}"
    if len(data) > LINE_POSTBACK_DATA_MAX_LENGTH:
        return None
    return data


def _decode_next_search_data(data: str) -> tuple[str, int, int] | None:
    raw = (data or "").strip()
    if not raw.startswith(PRODUCT_SEARCH_NEXT_PREFIX):
        return None
    encoded = raw.replace(PRODUCT_SEARCH_NEXT_PREFIX, "", 1).strip()
    if not encoded:
        return None
    try:
        padded = encoded + ("=" * (-len(encoded) % 4))
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        query = str(payload.get("q") or "").strip()
        offset = max(int(payload.get("o") or 0), 0)
        limit = max(int(payload.get("l") or PRODUCT_SEARCH_PAGE_SIZE), 1)
    except Exception:
        return None
    if not query:
        return None
    return query, offset, limit


def is_product_search_next_postback(data: str) -> bool:
    return (data or "").strip().startswith(PRODUCT_SEARCH_NEXT_PREFIX)


def _qr_page_action(query: str, offset: int, limit: int, *, label: str, display: str) -> dict | None:
    data = _encode_next_search_data(query, offset, limit)
    if not data:
        return None
    return {
        "type": "action",
        "action": {
            "type": "postback",
            "label": label,
            "data": data,
            "displayText": display,
        },
    }


def build_product_search_quick_reply(
    result: dict,
    query: str,
    max_items: int = 13,
) -> dict | None:
    items_src = result.get("items") or []
    if not items_src:
        return None

    items: list[dict] = []
    seen: set[str] = set()
    total = int(result.get("total", 0) or 0)
    offset = max(int(result.get("offset", 0) or 0), 0)
    limit = max(int(result.get("limit", PRODUCT_SEARCH_PAGE_SIZE) or 0), 1)

    if offset > 0:
        previous_action = _qr_page_action(
            query,
            max(offset - limit, 0),
            limit,
            label=f"ก่อนหน้า {limit}",
            display=f"ดูผลลัพธ์ก่อนหน้า {limit} รายการ",
        )
        if previous_action:
            items.append(previous_action)

    for product in items_src:
        bcode = _safe_text(product.get("bcode"), "")
        if not bcode or bcode in seen:
            continue
        seen.add(bcode)
        items.append(_qr_pick_bcode_action(bcode))
        if len(items) >= max_items:
            break

    next_offset = offset + len(items_src)
    if total > next_offset and len(items) < max_items:
        next_action = _qr_page_action(
            query,
            next_offset,
            limit,
            label=f"ถัดไป {limit}",
            display=f"ดูผลลัพธ์ถัดไป {limit} รายการ",
        )
        if next_action:
            items.append(next_action)

    return {"items": items} if items else None


def handle_product_query_response(
    engine,
    user_text: str,
    access: dict | None = None,
    limit: int = PRODUCT_SEARCH_PAGE_SIZE,
    offset: int = 0,
) -> dict:
    del engine  # Live PARTS9 engines come from parts9_explorer, not the app DB.
    hits, err = _search_live_products(user_text)
    if err and not hits:
        return {"type": "text", "text": err}

    result = _page(hits, limit=limit, offset=offset)
    access_group = ((access or {}).get("access_group") or "").strip().lower()
    can_see_cost = access_group in {"admin", "exec"}
    text = format_product_answer(result, can_see_cost=can_see_cost)
    response: dict[str, Any] = {"type": "text", "text": text}

    bcode = _extract_single_bcode(result)
    if bcode:
        response["quickReply"] = build_product_quick_reply(bcode)
    else:
        quick_reply = build_product_search_quick_reply(result, user_text)
        if quick_reply:
            response["quickReply"] = quick_reply
    return response


def handle_product_search_next_postback(
    engine,
    data: str,
    access: dict | None = None,
) -> dict:
    decoded = _decode_next_search_data(data)
    if not decoded:
        return {
            "type": "text",
            "text": "ไม่พบข้อมูลค้นหาต่อ กรุณาค้นหาสินค้าใหม่อีกครั้ง",
        }
    query, offset, limit = decoded
    return handle_product_query_response(
        engine,
        query,
        access=access,
        limit=limit,
        offset=offset,
    )
