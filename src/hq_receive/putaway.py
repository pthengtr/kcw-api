"""Service 3 — Putaway (mobile): per-line partial storing on top of Service 2.

Never touches QTYOH2. Stored qty is capped at sellable received qty
(received - quarantine). Product photo capture reuses the existing
parts9_explorer pipeline (pictures/product/{bcode}/...).
"""
from __future__ import annotations

from typing import Any

from src.hq_receive import db, db_v2
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.rules import line_stock_qty
from src.stock_check import parts9 as _parts9
from src.stock_check.config import get_stock_check_settings


def _current_locations(bcodes: list[str]) -> dict[str, str]:
    """Latest HQ ICMAS.LOCATION1 per bcode (best effort; empty map if PARTS9 is unreachable)."""
    codes = [str(b).strip() for b in bcodes if str(b or "").strip()]
    if not codes:
        return {}
    try:
        return {p.bcode: p.location1 for p in _parts9.get_products_by_bcodes(codes)}
    except Exception:  # noqa: BLE001 - location default is optional; never block putaway view
        return {}


def _photo_urls(bcode: str) -> list[str]:
    """Public URLs of the photos that actually exist for ``bcode`` (same storage as the explorer)."""
    from src.handlers.image import (
        SUPABASE_IMAGE_BUCKET,
        _list_expected_image_items,
        build_public_storage_url,
    )

    return [
        build_public_storage_url(SUPABASE_IMAGE_BUCKET, it["path"], version=it.get("version") or None)
        for it in _list_expected_image_items(bcode)
    ]


def _product_photos(bcodes: list[str]) -> dict[str, list[str]]:
    """Existing photo URLs per bcode (best effort; storage failures just mean 'no photo')."""
    codes = sorted({str(b).strip() for b in bcodes if str(b or "").strip()})
    if not codes:
        return {}

    def one(code: str) -> list[str]:
        try:
            return _photo_urls(code)
        except Exception:  # noqa: BLE001 - photos are optional; never block the putaway view
            return []

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=min(8, len(codes))) as pool:
        return dict(zip(codes, pool.map(one, codes)))


def _sync_product_location(bcode: str, location1: str) -> None:
    """Write a changed/added location back to ICMAS, same rules as stock-check update_location.

    Only LOCATION1 is touched (never stock). Blank input never clears an existing location.
    """
    new_loc = _parts9.normalize_location1(location1)
    if not new_loc:
        return
    product = _parts9.get_product_by_bcode(bcode)
    if not product:
        raise HqReceiveError("product_not_found", "ไม่พบสินค้าในข้อมูลสินค้าหลัก")
    if new_loc == (product.location1 or "").strip():
        return
    if not get_stock_check_settings().pos_mssql_writer_username:
        raise HqReceiveError("no_writer", "ยังไม่ได้ตั้งค่า writer สำหรับแก้ Location")
    try:
        _parts9.update_product_location(product.bcode, location1=new_loc)
    except (ValueError, RuntimeError) as exc:
        raise HqReceiveError("location_update_failed", str(exc)) from exc


def _storable_for_line(line: dict[str, Any]) -> float:
    if str(line.get("status") or "ok").lower() == "hold":
        return 0.0
    quarantine = float(line.get("quarantine_qty") or 0)
    return max(0.0, line_stock_qty(line) - quarantine)


def _stored_for_receipt(receipt_id: str) -> dict[Any, float]:
    totals: dict[Any, float] = {}
    for log in db_v2.list_putaway(receipt_id=receipt_id):
        key = (log.get("receipt_id"), int(log.get("line_no") or 0))
        totals[key] = totals.get(key, 0.0) + float(log.get("qty_stored") or 0)
    return totals


def _ts(value: Any) -> Any:
    from datetime import datetime, timezone

    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _has_current_print_job(
    receipt_id: str, increases: dict[str, str], jobs_by_rid: dict[str, list[dict[str, Any]]] | None = None
) -> bool:
    """A print job counts unless a later bill edit raised the printable qty (reprint needed)."""
    if jobs_by_rid is None:
        jobs = db.list_print_jobs(receipt_id=receipt_id, limit=50)
    else:
        jobs = jobs_by_rid.get(receipt_id) or []
    if not jobs:
        return False
    since = _ts(increases.get(receipt_id))
    if since is None:
        return True
    return any((_ts(j.get("created_at")) or since) > since for j in jobs)


def _received_date(row: dict[str, Any]) -> str:
    """ISO date (YYYY-MM-DD) the goods were received; same fallback as the receive history tab."""
    return str(row.get("receive_date") or row.get("confirmed_at") or row.get("updated_at") or "")[:10]


def _bill_fields(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "vendor_billno": str(row.get("vendor_billno") or "").strip(),
        "receive_date": _received_date(row),
    }


_LINE_STAGE_COLS = (
    "receipt_id,line_no,status,qty,bill_qty,received_qty,free_qty,quarantine_qty"
)


def _stage_rollup(*, include_receipts: bool = True) -> dict[str, Any]:
    """Compute putaway stages with batched queries (no per-bill N+1)."""
    history = db.list_history(limit=100)
    closures = db_v2.list_putaway_closures()
    increases = db_v2.sticker_increase_map()

    open_ids: list[str] = []
    for r in history:
        if str(r.get("status") or "") != "confirmed":
            continue
        rid = str(r.get("receipt_id") or "")
        if not rid or closures.get(rid):
            continue
        open_ids.append(rid)

    receipts = db.get_receipts_batch(
        open_ids, with_lines=True, line_columns=_LINE_STAGE_COLS
    )
    putaway_logs = db_v2.list_putaway_for_receipts(open_ids)
    stored_by_key: dict[tuple[str, int], float] = {}
    for log in putaway_logs:
        key = (str(log.get("receipt_id") or ""), int(log.get("line_no") or 0))
        stored_by_key[key] = stored_by_key.get(key, 0.0) + float(log.get("qty_stored") or 0)

    jobs_by_rid: dict[str, list[dict[str, Any]]] = {rid: [] for rid in open_ids}
    for job in db.list_print_jobs_for_receipts(open_ids):
        rid = str(job.get("receipt_id") or "")
        if rid in jobs_by_rid:
            jobs_by_rid[rid].append(job)

    out: list[dict[str, Any]] = []
    counts = {"waiting_print": 0, "waiting_store": 0, "partial": 0, "done": 0, "closed": 0}

    # Keep history order so the putaway list / status rollup stay stable.
    for r in history:
        if str(r.get("status") or "") != "confirmed":
            continue
        rid = str(r.get("receipt_id") or "")
        if not rid:
            continue
        closure = closures.get(rid)
        if closure:
            counts["closed"] = counts.get("closed", 0) + 1
            if include_receipts:
                out.append({
                    "receipt_id": r.get("receipt_id"),
                    "short_id": r.get("short_id"),
                    "vendor_acctno": r.get("vendor_acctno"),
                    "vendor_name": r.get("vendor_name"),
                    "pimas_billno": r.get("pimas_billno"),
                    **_bill_fields(r),
                    "storable_qty": 0.0,
                    "stored_qty": 0.0,
                    "stage": "closed",
                    "closed_reason": closure.get("reason"),
                })
            continue
        full = receipts.get(rid)
        if not full:
            continue
        storable = 0.0
        stored = 0.0
        for ln in full.get("lines") or []:
            if str(ln.get("status") or "ok").lower() == "hold":
                continue
            storable += _storable_for_line(ln)
            stored += stored_by_key.get((rid, int(ln.get("line_no") or 0)), 0.0)
        has_print_job = _has_current_print_job(rid, increases, jobs_by_rid)
        if stored + 1e-9 >= storable and storable > 0:
            stage = "done"
        elif stored > 0:
            stage = "partial"
        elif has_print_job:
            stage = "waiting_store"
        else:
            stage = "waiting_print"
        counts[stage] = counts.get(stage, 0) + 1
        if include_receipts:
            out.append({
                "receipt_id": r.get("receipt_id"),
                "short_id": r.get("short_id"),
                "vendor_acctno": r.get("vendor_acctno"),
                "vendor_name": r.get("vendor_name"),
                "pimas_billno": r.get("pimas_billno"),
                **_bill_fields(r),
                "storable_qty": storable,
                "stored_qty": stored,
                "stage": stage,
            })

    result: dict[str, Any] = {"counts": counts}
    if include_receipts:
        result["receipts"] = out
    return result


def queue_payload() -> dict[str, Any]:
    """Rollup for the Service 2 top bar + putaway list.

    stages per receipt: waiting_print | waiting_store | partial | done
    (printed vs stored is computed from putaway logs vs storable qty).
    """
    return _stage_rollup(include_receipts=True)


def counts_payload() -> dict[str, Any]:
    """Status-bar only: stage counts without shipping the full receipt list."""
    return _stage_rollup(include_receipts=False)


def detail_payload(receipt_id: str) -> dict[str, Any]:
    receipt = db.get_receipt(receipt_id)
    stored_map = _stored_for_receipt(receipt_id)
    lines = []
    codes = [str(ln.get("bcode") or "") for ln in receipt.get("lines") or []]
    current = _current_locations(codes)
    photos = _product_photos(codes)
    for ln in receipt.get("lines") or []:
        key = (receipt_id, int(ln.get("line_no") or 0))
        storable = _storable_for_line(ln)
        stored = stored_map.get(key, 0.0)
        bcode = str(ln.get("bcode") or "").strip()
        lines.append({
            **ln,
            "location1": current.get(bcode) or ln.get("location1") or "",
            "photos": photos.get(bcode, []),
            "photo": (photos.get(bcode) or [""])[0],
            "storable_qty": storable,
            "stored_qty": stored,
            "remaining_qty": max(0.0, storable - stored),
        })
    closure = db_v2.list_putaway_closures().get(str(receipt_id))
    if closure:
        # Closed backlog: nothing left to store (stored_qty stays as the real logs say).
        for ln in lines:
            ln["remaining_qty"] = 0.0
    return {"receipt": receipt, "lines": lines, "closure": closure}


def close_without_putaway(*, receipt_ids: list[str], reason: str, closed_by: str = "") -> list[dict[str, Any]]:
    """Close print + putaway backlog for confirmed receipts stored outside the system.

    Writes only a closure record: no putaway/print rows, no stock, AP, PO or receipt change.
    """
    why = str(reason or "").strip()
    if not why:
        raise HqReceiveError("reason_required", "ต้องระบุเหตุผล")
    out = []
    for rid in receipt_ids:
        receipt = db.get_receipt(str(rid))
        if str(receipt.get("status") or "") != "confirmed":
            raise HqReceiveError("not_confirmed", "ปิดงานได้เฉพาะบิลที่รับเข้าแล้ว")
        out.append(db_v2.close_putaway(receipt_id=str(rid), reason=why, closed_by=closed_by))
    return out


def undo_putaway(*, receipt_id: str, line_nos: list[int], reason: str, undone_by: str = "") -> dict[str, Any]:
    """Undo the stored qty of some lines of a confirmed receipt (soft; logs kept for audit).

    Used before amending a bill whose stored line must be removed or reduced. Only the
    putaway logs change: stock, AP, PO and ICMAS.LOCATION1 are left as they are.
    """
    why = str(reason or "").strip()
    if not why:
        raise HqReceiveError("reason_required", "ต้องระบุเหตุผลการยกเลิกการจัดเก็บ")
    try:
        nos = sorted({int(n) for n in line_nos or [] if int(n) > 0})
    except (TypeError, ValueError):
        raise HqReceiveError("bad_line", "ข้อมูลรายการไม่ถูกต้อง") from None
    if not nos:
        raise HqReceiveError("bad_line", "ไม่ได้เลือกรายการที่จะยกเลิกการจัดเก็บ")
    rid = str(receipt_id or "").strip()
    receipt = db.get_receipt(rid)
    # Allow undo while soft-unlocked (editing) so staff can clear putaway before amend save.
    if str(receipt.get("status") or "") not in {"confirmed", "editing"}:
        raise HqReceiveError(
            "not_confirmed", "ยกเลิกการจัดเก็บได้เฉพาะบิลที่รับเข้าแล้ว (และไม่อยู่ระหว่างบันทึกการแก้ไข)"
        )
    bill_nos = {int(ln.get("line_no") or 0) for ln in receipt.get("lines") or []}
    missing = [n for n in nos if n not in bill_nos]
    if missing:
        raise HqReceiveError("not_found", f"ไม่พบรายการที่ {', '.join(map(str, missing))} ในบิลนี้")
    marked = db_v2.undo_putaway_logs(
        receipt_id=rid, line_nos=nos, undone_by=(undone_by or "")[:80], reason=why[:500]
    )
    if not marked:
        raise HqReceiveError("not_stored", "รายการที่เลือกยังไม่ได้จัดเก็บ — ไม่มีอะไรให้ยกเลิก")
    undone: dict[int, dict[str, Any]] = {}
    for row in marked:
        no = int(row.get("line_no") or 0)
        item = undone.setdefault(no, {"line_no": no, "bcode": row.get("bcode"), "qty": 0.0})
        item["qty"] += float(row.get("qty_stored") or 0)
    return {"receipt_id": rid, "undone": [undone[n] for n in sorted(undone)]}


def confirm_store(*, receipt_id: str, line_no: int, qty_stored: float,
                  location1: str | None = None, stored_by: str = "") -> dict[str, Any]:
    receipt = db.get_receipt(receipt_id)
    if str(receipt.get("status") or "") != "confirmed":
        raise HqReceiveError("not_confirmed", "รับเข้าแล้วยังไม่ confirm")
    target = None
    for ln in receipt.get("lines") or []:
        if int(ln.get("line_no") or 0) == int(line_no):
            target = ln
            break
    if not target:
        raise HqReceiveError("not_found", "ไม่พบรายการที่บรรทัดนี้")
    if str(receipt_id) in db_v2.list_putaway_closures():
        raise HqReceiveError("putaway_closed", "ปิดงานจัดเก็บบิลนี้แล้ว")
    storable = _storable_for_line(target)
    already = _stored_for_receipt(receipt_id).get((receipt_id, int(line_no)), 0.0)
    qty = float(qty_stored or 0)
    if qty <= 0:
        raise HqReceiveError("bad_qty", "จำนวนจัดเก็บต้องมากกว่า 0")
    if already + qty > storable + 1e-9:
        raise HqReceiveError("over_store", "จำนวนจัดเก็บเกินยอดค้างจัดเก็บ")
    bcode = str(target.get("bcode") or "")
    if location1 is not None and str(location1).strip():
        loc = _parts9.normalize_location1(location1) or None
        _sync_product_location(bcode, loc or "")
    else:
        loc = (_current_locations([bcode]).get(bcode.strip()) or target.get("location1") or "")[:10] or None
    return db_v2.save_putaway({
        "receipt_id": str(receipt_id),
        "line_no": int(line_no),
        "bcode": bcode,
        "qty_stored": qty,
        "location1": loc,
        "stored_by": (stored_by or "")[:80],
        "note": None,
    })


def _request_id(item: dict[str, Any]) -> str:
    """Client idempotency key; only a valid UUID is usable as putaway_logs.log_id."""
    import uuid

    try:
        return str(uuid.UUID(str(item.get("request_id") or "").strip()))
    except ValueError:
        return ""


def confirm_store_batch(*, receipt_id: str, items: list[dict[str, Any]], stored_by: str = "") -> list[dict[str, Any]]:
    """Store several lines of one receipt; returns one result per item, in request order.

    Every item is validated first (line exists, qty > 0, within remaining qty, no duplicate
    line in the request); only valid items are written, so one bad line never blocks the rest.
    An item may carry ``request_id``: a retry with an id already logged is reported as
    ``duplicate`` without writing again. Receipt-level problems still raise HqReceiveError.
    """
    receipt = db.get_receipt(receipt_id)
    if str(receipt.get("status") or "") != "confirmed":
        raise HqReceiveError("not_confirmed", "รับเข้าแล้วยังไม่ confirm")
    if str(receipt_id) in db_v2.list_putaway_closures():
        raise HqReceiveError("putaway_closed", "ปิดงานจัดเก็บบิลนี้แล้ว")
    lines = {int(ln.get("line_no") or 0): ln for ln in receipt.get("lines") or []}
    logs = db_v2.list_putaway(receipt_id=receipt_id, include_undone=True)
    logged_ids = {str(lg.get("log_id")) for lg in logs if lg.get("log_id")}
    stored = _stored_for_receipt(receipt_id)

    results: list[dict[str, Any]] = [{} for _ in items or []]
    plan: list[tuple[int, dict[str, Any], dict[str, Any], float]] = []
    seen: set[int] = set()
    for idx, item in enumerate(items or []):
        try:
            line_no = int(item.get("line_no") or 0)
            qty = float(item.get("qty_stored") or 0)
        except (TypeError, ValueError):
            results[idx] = {"line_no": item.get("line_no"), "ok": False, "error": "bad_qty",
                            "message": "ข้อมูลรายการไม่ถูกต้อง"}
            continue
        res: dict[str, Any] = {"line_no": line_no, "ok": False}
        results[idx] = res
        req_id = _request_id(item)
        if req_id and req_id in logged_ids:
            res.update(ok=True, duplicate=True, qty_stored=qty)
            continue
        target = lines.get(line_no)
        if line_no in seen:
            res.update(error="duplicate_line", message="มีรายการนี้ซ้ำในคำขอเดียวกัน")
        elif not target:
            res.update(error="not_found", message="ไม่พบรายการที่บรรทัดนี้")
        elif qty <= 0:
            res.update(error="bad_qty", message="จำนวนจัดเก็บต้องมากกว่า 0")
        elif stored.get((receipt_id, line_no), 0.0) + qty > _storable_for_line(target) + 1e-9:
            res.update(error="over_store", message="จำนวนจัดเก็บเกินยอดค้างจัดเก็บ")
        else:
            plan.append((idx, item, target, qty))
        seen.add(line_no)

    for idx, item, target, qty in plan:
        res = results[idx]
        bcode = str(target.get("bcode") or "")
        try:
            if str(item.get("location1") or "").strip():
                loc = _parts9.normalize_location1(item.get("location1")) or None
                _sync_product_location(bcode, loc or "")
            else:
                loc = (_current_locations([bcode]).get(bcode.strip()) or target.get("location1") or "")[:10] or None
            payload = {
                "receipt_id": str(receipt_id),
                "line_no": res["line_no"],
                "bcode": bcode,
                "qty_stored": qty,
                "location1": loc,
                "stored_by": (stored_by or "")[:80],
                "note": None,
            }
            req_id = _request_id(item)
            if req_id:
                payload["log_id"] = req_id
            res.update(ok=True, qty_stored=qty, log=db_v2.save_putaway(payload))
        except HqReceiveError as exc:
            res.update(error=exc.code, message=exc.message)
        except Exception as exc:  # noqa: BLE001 - report per item, keep storing the others
            res.update(error="server_error", message=str(exc))
    return results


def upload_missing_product_photo(*, bcode: str, image_bytes: bytes, content_type: str = "image/jpeg") -> dict[str, Any]:
    """Optional photo capture for products without a photo. Never blocks storing."""
    from src.parts9_explorer.writes import ExplorerWriteError, upload_product_image_bytes

    try:
        out = upload_product_image_bytes(bcode, image_bytes, content_type=content_type)
    except ExplorerWriteError as exc:
        raise HqReceiveError(exc.code, exc.message) from exc
    photos = out.get("photos") or []
    return {**out, "photo": photos[0] if photos else ""}
