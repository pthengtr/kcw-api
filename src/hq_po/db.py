from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from supabase import Client, create_client

from src.hq_po.config import get_hq_po_settings
from src.hq_po.guards import HqPoError

SCHEMA = "hq_po"


def _iclow_ids(raw_ids: list[int]) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for raw in raw_ids:
        try:
            iclow_id = int(raw)
        except (TypeError, ValueError):
            continue
        if iclow_id > 0 and iclow_id not in seen:
            seen.add(iclow_id)
            ids.append(iclow_id)
    return ids



@lru_cache
def get_hq_po_supabase_client() -> Client:
    settings = get_hq_po_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HqPoError("supabase_missing", "ยังไม่ได้ตั้ง Supabase สำหรับใบสั่งซื้อ")
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def _table(client: Client, name: str):
    return client.schema(SCHEMA).from_(name)


def _rows(resp) -> list[dict[str, Any]]:
    return [dict(row) for row in (resp.data or [])]


def _first(resp) -> dict[str, Any]:
    data = resp.data
    if isinstance(data, list):
        return dict(data[0]) if data else {}
    if isinstance(data, dict):
        return dict(data)
    return {}


def open_lines_for_iclow(client: Client, iclow_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Open PO lines keyed by ICLOW id. The unique index blocks a second one."""
    ids: list[int] = []
    seen: set[int] = set()
    for raw in iclow_ids:
        try:
            iclow_id = int(raw)
        except (TypeError, ValueError):
            continue
        if iclow_id > 0 and iclow_id not in seen:
            seen.add(iclow_id)
            ids.append(iclow_id)
    found: dict[int, dict[str, Any]] = {}
    for start in range(0, len(ids), 250):
        chunk = ids[start : start + 250]
        lines = _rows(
            _table(client, "lines")
            .select("iclow_id,bcode,order_id,line_id")
            .in_("iclow_id", chunk)
            .is_("canceled_at", "null")
            .execute()
        )
        if not lines:
            continue
        order_ids = list({row.get("order_id") for row in lines if row.get("order_id")})
        parents = (
            _rows(
                _table(client, "orders")
                .select("order_id,docno")
                .in_("order_id", order_ids)
                .execute()
            )
            if order_ids
            else []
        )
        by_order = {row.get("order_id"): row for row in parents}
        for line in lines:
            try:
                iclow_id = int(line.get("iclow_id"))
            except (TypeError, ValueError):
                continue
            parent = by_order.get(line.get("order_id")) or {}
            found[iclow_id] = {
                "iclow_id": iclow_id,
                "bcode": line.get("bcode"),
                "docno": str(parent.get("docno") or "").strip(),
                "order_id": line.get("order_id"),
                "line_id": line.get("line_id"),
            }
    return found


def insert_order(
    client: Client,
    *,
    short_id: str,
    docno: str,
    vendor_acctno: str,
    vendor_name: str | None,
    ordered_by: str | None,
    lines: list[dict[str, Any]],
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    header = _first(
        _table(client, "orders")
        .insert(
            {
                "short_id": short_id,
                "docno": docno,
                "vendor_acctno": vendor_acctno,
                "vendor_name": vendor_name,
                "status": "ordered",
                "ordered_by": ordered_by,
                "ordered_at": now,
                "updated_at": now,
            }
        )
        .execute()
    )
    order_id = header.get("order_id")
    if not order_id:
        raise HqPoError("supabase_write", "บันทึกหัวใบสั่งซื้อไม่สำเร็จ")
    payload = []
    for line in lines:
        payload.append(
            {
                "order_id": order_id,
                "iclow_id": int(line["iclow_id"]),
                "bcode": line["bcode"],
                "descr": line.get("descr"),
                "qty": line["qty"],
                "ui": line.get("ui"),
                "propose_meta": line.get("propose_meta"),
            }
        )
    try:
        stored = _rows(_table(client, "lines").insert(payload).execute())
    except Exception:
        _table(client, "orders").delete().eq("order_id", order_id).execute()
        raise
    if len(stored) != len(payload):
        _table(client, "orders").delete().eq("order_id", order_id).execute()
        raise HqPoError("supabase_write", "บันทึกรายการใบสั่งซื้อไม่ครบ")
    header["lines"] = stored
    return header


def mark_line_canceled(
    client: Client, order_id: str, line_id: str, *, reason: str | None = None
) -> bool:
    """Mark one PO line canceled. Returns True when the order has no open lines left."""
    now = datetime.now(timezone.utc).isoformat()
    updated = _rows(
        _table(client, "lines")
        .update({"canceled_at": now})
        .eq("order_id", order_id)
        .eq("line_id", line_id)
        .is_("canceled_at", "null")
        .execute()
    )
    if not updated:
        raise HqPoError("missing", "ไม่พบรายการนี้ในใบสั่งซื้อ")
    open_lines = _rows(
        _table(client, "lines")
        .select("line_id")
        .eq("order_id", order_id)
        .is_("canceled_at", "null")
        .execute()
    )
    if open_lines:
        _table(client, "orders").update({"updated_at": now}).eq("order_id", order_id).execute()
        return False
    _table(client, "orders").update(
        {
            "status": "canceled",
            "canceled_at": now,
            "cancel_reason": (reason or "line_canceled")[:300] or None,
            "updated_at": now,
        }
    ).eq("order_id", order_id).eq("status", "ordered").execute()
    return True


def mark_order_canceled(client: Client, order_id: str, *, reason: str | None = None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    _table(client, "lines").update({"canceled_at": now}).eq("order_id", order_id).is_(
        "canceled_at", "null"
    ).execute()
    _table(client, "orders").update(
        {
            "status": "canceled",
            "canceled_at": now,
            "cancel_reason": (reason or "")[:300] or None,
            "updated_at": now,
        }
    ).eq("order_id", order_id).execute()


def reopen_stamp_failed_order(
    client: Client, order_id: str, *, line_ids: list[str]
) -> None:
    """Reopen a stamp_failed PO for the recoverable lines only."""
    wanted = [str(line_id or "").strip() for line_id in line_ids if str(line_id or "").strip()]
    if not wanted:
        raise HqPoError("empty", "ไม่มีรายการที่กู้คืนได้")
    now = datetime.now(timezone.utc).isoformat()
    for line_id in wanted:
        updated = _rows(
            _table(client, "lines")
            .update({"canceled_at": None})
            .eq("order_id", order_id)
            .eq("line_id", line_id)
            .execute()
        )
        if not updated:
            raise HqPoError("missing", f"กู้คืนรายการ {line_id} ไม่ได้")
    updated_order = _rows(
        _table(client, "orders")
        .update(
            {
                "status": "ordered",
                "canceled_at": None,
                "cancel_reason": None,
                "updated_at": now,
            }
        )
        .eq("order_id", order_id)
        .eq("status", "canceled")
        .eq("cancel_reason", "stamp_failed")
        .execute()
    )
    if not updated_order:
        raise HqPoError("missing", "ไม่พบใบสั่งซื้อที่กู้คืนได้")


def get_order(client: Client, order_id: str) -> dict[str, Any] | None:
    header = _first(
        _table(client, "orders").select("*").eq("order_id", order_id).limit(1).execute()
    )
    if not header:
        return None
    header["lines"] = _rows(
        _table(client, "lines").select("*").eq("order_id", order_id).order("bcode").execute()
    )
    return header


def get_order_by_docno(client: Client, docno: str) -> dict[str, Any] | None:
    """Load a PO by document number, including later-canceled lines."""
    key = (docno or "").strip()
    if not key:
        return None
    header = _first(
        _table(client, "orders").select("*").eq("docno", key[:80]).limit(1).execute()
    )
    if not header:
        return None
    header["lines"] = _rows(
        _table(client, "lines")
        .select("*")
        .eq("order_id", header["order_id"])
        .order("bcode")
        .execute()
    )
    return header


def list_orders(client: Client, *, limit: int = 80) -> list[dict[str, Any]]:
    lim = max(1, min(int(limit or 80), 200))
    headers = _rows(
        _table(client, "orders")
        .select("*")
        .eq("status", "ordered")
        .order("ordered_at", desc=True)
        .limit(lim)
        .execute()
    )
    if not headers:
        return []
    ids = [row["order_id"] for row in headers if row.get("order_id")]
    lines = _rows(
        _table(client, "lines").select("*").in_("order_id", ids).is_("canceled_at", "null").execute()
    )
    by_order: dict[str, list[dict[str, Any]]] = {order_id: [] for order_id in ids}
    for line in lines:
        parent = line.get("order_id")
        if parent in by_order:
            by_order[parent].append(line)
    for header in headers:
        header["lines"] = by_order.get(header.get("order_id"), [])
    return headers


_TRACK_FETCH_PAGE = 1000
_TRACK_FETCH_MAX = 5000


def _fetch_range(query, *, limit: int) -> list[dict[str, Any]]:
    """Page through PostgREST results so a high limit is not silently capped at 1000."""
    lim = max(1, min(int(limit or 1), _TRACK_FETCH_MAX))
    out: list[dict[str, Any]] = []
    while len(out) < lim:
        start = len(out)
        end = min(start + _TRACK_FETCH_PAGE, lim) - 1
        batch = _rows(query.range(start, end).execute())
        if not batch:
            break
        out.extend(batch)
        if len(batch) < (end - start + 1):
            break
    return out


def search_track_po_lines(
    client: Client,
    *,
    q: str = "",
    bcode: str = "",
    vendor: str = "",
    docno: str = "",
    date_from: str = "",
    date_to: str = "",
    iclow_id: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """PO lines + order header fields for track history (beyond the 80-PO list).

    Includes canceled lines/orders so ประวัติ can show ยกเลิก / นำออก.
    Caller should request a high ``limit`` when filtering/paginating in memory.
    """
    lim = max(1, min(int(limit or 100), _TRACK_FETCH_MAX))
    code = str(bcode or "").strip()
    acct = str(vendor or "").strip()
    po = str(docno or "").strip()
    text_q = str(q or "").strip()
    d0 = str(date_from or "").strip()[:10]
    d1 = str(date_to or "").strip()[:10]

    order_ids: list[str] | None = None
    if po or acct or d0 or d1 or (text_q and text_q.upper().startswith("HP")):
        oq = _table(client, "orders").select(
            "order_id,docno,vendor_acctno,vendor_name,ordered_by,ordered_at,status,cancel_reason"
        )
        if po:
            oq = oq.ilike("docno", f"%{po}%")
        elif text_q and text_q.upper().startswith("HP"):
            oq = oq.ilike("docno", f"%{text_q}%")
        if acct:
            oq = oq.or_(f"vendor_acctno.ilike.%{acct}%,vendor_name.ilike.%{acct}%")
        if d0:
            oq = oq.gte("ordered_at", f"{d0}T00:00:00+00:00")
        if d1:
            oq = oq.lte("ordered_at", f"{d1}T23:59:59.999+00:00")
        header_cap = min(max(lim * 3, lim), _TRACK_FETCH_MAX)
        headers = _fetch_range(oq.order("ordered_at", desc=True), limit=header_cap)
        order_ids = [str(h["order_id"]) for h in headers if h.get("order_id")]
        if not order_ids and (po or (text_q and text_q.upper().startswith("HP"))):
            return []
        by_order = {str(h["order_id"]): h for h in headers}
    else:
        by_order = {}

    lq = _table(client, "lines").select(
        "line_id,order_id,iclow_id,bcode,descr,qty,ui,canceled_at,created_at"
    )
    if iclow_id:
        lq = lq.eq("iclow_id", int(iclow_id))
    if code:
        lq = lq.ilike("bcode", f"{code}%")
    elif text_q and not text_q.upper().startswith("HP"):
        # Product code / name / model-ish text on the line.
        lq = lq.or_(f"bcode.ilike.%{text_q}%,descr.ilike.%{text_q}%")
    if order_ids is not None:
        if not order_ids:
            return []
        lines: list[dict[str, Any]] = []
        for start in range(0, len(order_ids), 80):
            chunk = order_ids[start : start + 80]
            lines.extend(
                _fetch_range(
                    lq.in_("order_id", chunk).order("created_at", desc=True),
                    limit=_TRACK_FETCH_MAX,
                )
            )
    else:
        lines = _fetch_range(lq.order("created_at", desc=True), limit=lim)

    missing = [
        str(line.get("order_id") or "")
        for line in lines
        if line.get("order_id") and str(line.get("order_id")) not in by_order
    ]
    missing = list(dict.fromkeys(missing))
    for start in range(0, len(missing), 80):
        chunk = missing[start : start + 80]
        for header in _rows(
            _table(client, "orders")
            .select(
                "order_id,docno,vendor_acctno,vendor_name,ordered_by,ordered_at,status,cancel_reason"
            )
            .in_("order_id", chunk)
            .execute()
        ):
            by_order[str(header["order_id"])] = header

    # Optional free-text vendor match when the user typed a company name into q
    # and we did not already filter orders by vendor.
    if text_q and not acct and not text_q.upper().startswith("HP") and not code:
        needle = text_q.lower()
        filtered: list[dict[str, Any]] = []
        for line in lines:
            header = by_order.get(str(line.get("order_id") or "")) or {}
            blob = " ".join(
                [
                    str(line.get("bcode") or ""),
                    str(line.get("descr") or ""),
                    str(header.get("docno") or ""),
                    str(header.get("vendor_acctno") or ""),
                    str(header.get("vendor_name") or ""),
                ]
            ).lower()
            if needle in blob:
                filtered.append(line)
        lines = filtered

    out: list[dict[str, Any]] = []
    for line in lines:
        header = by_order.get(str(line.get("order_id") or "")) or {}
        if not header:
            continue
        if acct:
            hay = f"{header.get('vendor_acctno') or ''} {header.get('vendor_name') or ''}".lower()
            if acct.lower() not in hay:
                continue
        if d0 or d1:
            ordered_at = str(header.get("ordered_at") or "")[:10]
            if d0 and ordered_at and ordered_at < d0:
                continue
            if d1 and ordered_at and ordered_at > d1:
                continue
        out.append(
            {
                **line,
                "docno": header.get("docno"),
                "vendor_acctno": header.get("vendor_acctno"),
                "vendor_name": header.get("vendor_name"),
                "ordered_by": header.get("ordered_by"),
                "ordered_at": header.get("ordered_at"),
                "order_status": header.get("status"),
                "cancel_reason": header.get("cancel_reason"),
            }
        )
        if len(out) >= lim:
            break
    return out


def release_marks_for(client: Client, iclow_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Cancel decisions that send a ค้างรับ line back to รอสั่ง."""
    ids: list[int] = []
    seen: set[int] = set()
    for raw in iclow_ids:
        try:
            iclow_id = int(raw)
        except (TypeError, ValueError):
            continue
        if iclow_id > 0 and iclow_id not in seen:
            seen.add(iclow_id)
            ids.append(iclow_id)
    found: dict[int, dict[str, Any]] = {}
    for start in range(0, len(ids), 250):
        chunk = ids[start : start + 250]
        rows = _rows(
            _table(client, "release_marks")
            .select("iclow_id,bcode,kind,previous_vendor,previous_vendor_name,previous_docno")
            .in_("iclow_id", chunk)
            .execute()
        )
        for row in rows:
            try:
                iclow_id = int(row.get("iclow_id"))
            except (TypeError, ValueError):
                continue
            found[iclow_id] = row
    return found


def upsert_release_mark(client: Client, row: dict[str, Any]) -> None:
    _table(client, "release_marks").upsert(row, on_conflict="iclow_id").execute()


def active_blocks_for_bcodes(client: Client, bcodes: list[str]) -> set[tuple[str, str]]:
    """Active (bcode, acctno) pairs. A cleared tag is not a block."""
    codes: list[str] = []
    seen: set[str] = set()
    for raw in bcodes:
        code = str(raw or "").strip()
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    found: set[tuple[str, str]] = set()
    for start in range(0, len(codes), 250):
        chunk = codes[start : start + 250]
        rows = _rows(
            _table(client, "product_vendor_blocks")
            .select("bcode,acctno")
            .in_("bcode", chunk)
            .is_("cleared_at", "null")
            .execute()
        )
        for row in rows:
            bcode = str(row.get("bcode") or "").strip()
            acct = str(row.get("acctno") or "").strip()
            if bcode and acct:
                found.add((bcode, acct))
    return found


def block_product_vendor(
    client: Client,
    *,
    bcode: str,
    acctno: str,
    reason: str,
    marked_by: str | None,
) -> None:
    """Remember that this product is not available from this account. Idempotent."""
    product = str(bcode or "").strip()
    acct = str(acctno or "").strip()
    if not product or not acct:
        raise HqPoError("missing", "ไม่มีสินค้าหรือเจ้าหนี้ให้ทำเครื่องหมาย")
    existing = _rows(
        _table(client, "product_vendor_blocks")
        .select("block_id")
        .eq("bcode", product)
        .eq("acctno", acct)
        .is_("cleared_at", "null")
        .limit(1)
        .execute()
    )
    if existing:
        return
    _table(client, "product_vendor_blocks").insert(
        {
            "bcode": product,
            "acctno": acct,
            "reason": (reason or "")[:80],
            "marked_by": (marked_by or "")[:120] or None,
        }
    ).execute()


def clear_product_vendor_block(client: Client, *, bcode: str, acctno: str) -> None:
    """The vendor has the product again. The old row stays, with cleared_at set."""
    product = str(bcode or "").strip()
    acct = str(acctno or "").strip()
    if not product or not acct:
        raise HqPoError("missing", "ไม่มีสินค้าหรือเจ้าหนี้ให้เอาเครื่องหมายออก")
    now = datetime.now(timezone.utc).isoformat()
    _table(client, "product_vendor_blocks").update({"cleared_at": now}).eq("bcode", product).eq(
        "acctno", acct
    ).is_("cleared_at", "null").execute()


def _qtymin_column_missing(exc: Exception) -> bool:
    """True when PostgREST says the optional ``qtymin`` draft column is not deployed yet."""
    text = str(exc).lower()
    return "qtymin" in text and (
        "pgrst204" in text or "schema cache" in text or "does not exist" in text or "42703" in text
    )


_WAITING_DRAFT_COLS = (
    "iclow_id,bcode,qty,ui,vendor_acctno,vendor_name,{qtymin}"
    "base_qty,base_vendor,base_descr,updated_by,updated_at"
)
_EXTRA_DRAFT_COLS = "bcode,qty,ui,vendor_acctno,vendor_name,{qtymin}source,updated_by,updated_at"


def waiting_drafts_for(client: Client, iclow_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Shared waiting-list drafts keyed by ICLOW id."""
    ids = _iclow_ids(iclow_ids)
    found: dict[int, dict[str, Any]] = {}
    for start in range(0, len(ids), 250):
        chunk = ids[start : start + 250]
        try:
            resp = (
                _table(client, "waiting_drafts")
                .select(_WAITING_DRAFT_COLS.format(qtymin="qtymin,"))
                .in_("iclow_id", chunk)
                .execute()
            )
        except Exception as exc:
            if not _qtymin_column_missing(exc):
                raise
            resp = (
                _table(client, "waiting_drafts")
                .select(_WAITING_DRAFT_COLS.format(qtymin=""))
                .in_("iclow_id", chunk)
                .execute()
            )
        rows = _rows(resp)
        for row in rows:
            try:
                iclow_id = int(row.get("iclow_id"))
            except (TypeError, ValueError):
                continue
            found[iclow_id] = row
    return found


def list_extra_waiting_drafts(client: Client) -> list[dict[str, Any]]:
    """All shared catalog/peer drafts (no ICLOW id). Newest first."""
    def _fetch(cols: str):
        return (
            _table(client, "waiting_extra_drafts")
            .select(cols)
            .order("updated_at", desc=True)
            .execute()
        )

    try:
        return _rows(_fetch(_EXTRA_DRAFT_COLS.format(qtymin="qtymin,")))
    except Exception as exc:
        if not _qtymin_column_missing(exc):
            raise
        return _rows(_fetch(_EXTRA_DRAFT_COLS.format(qtymin="")))


def upsert_waiting_draft(client: Client, row: dict[str, Any]) -> dict[str, Any]:
    """Insert or replace one waiting draft. Shared across staff, not per browser."""
    now = datetime.now(timezone.utc).isoformat()
    payload = dict(row)
    payload["updated_at"] = now
    try:
        resp = _table(client, "waiting_drafts").upsert(payload, on_conflict="iclow_id").execute()
    except Exception as exc:
        if "qtymin" not in payload or not _qtymin_column_missing(exc):
            raise
        # qtymin migration not applied yet: still save qty / vendor.
        payload.pop("qtymin", None)
        resp = _table(client, "waiting_drafts").upsert(payload, on_conflict="iclow_id").execute()
    return _first(resp) or payload


def upsert_extra_waiting_draft(client: Client, row: dict[str, Any]) -> dict[str, Any]:
    """Insert or replace one catalog/peer draft keyed by bcode."""
    now = datetime.now(timezone.utc).isoformat()
    payload = dict(row)
    payload["updated_at"] = now
    try:
        resp = _table(client, "waiting_extra_drafts").upsert(payload, on_conflict="bcode").execute()
    except Exception as exc:
        if "qtymin" not in payload or not _qtymin_column_missing(exc):
            raise
        payload.pop("qtymin", None)
        resp = _table(client, "waiting_extra_drafts").upsert(payload, on_conflict="bcode").execute()
    return _first(resp) or payload


def delete_waiting_drafts(
    client: Client,
    *,
    iclow_ids: list[int] | None = None,
    bcodes: list[str] | None = None,
) -> None:
    """Drop drafts after order / dismiss / cancel. Missing rows are fine."""
    ids = _iclow_ids(iclow_ids or [])
    for start in range(0, len(ids), 250):
        chunk = ids[start : start + 250]
        _table(client, "waiting_drafts").delete().in_("iclow_id", chunk).execute()
    codes: list[str] = []
    seen: set[str] = set()
    for raw in bcodes or []:
        code = str(raw or "").strip()
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    for start in range(0, len(codes), 250):
        chunk = codes[start : start + 250]
        _table(client, "waiting_drafts").delete().in_("bcode", chunk).execute()
        try:
            _table(client, "waiting_extra_drafts").delete().in_("bcode", chunk).execute()
        except Exception:
            # Catalog/peer drafts table may lag a deploy; ICLOW draft cleanup still wins.
            pass


def insert_waiting_action_audit(
    client: Client,
    *,
    action: str,
    bcode: str,
    iclow_id: int | None = None,
    line_user_id: str | None = None,
    display_name: str | None = None,
    source: str = "hq-po",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append one waiting-list audit row. Caller decides best-effort vs raise."""
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    kind = str(action or "").strip()
    if kind not in ("dismiss_waiting", "cancel_waiting", "edit_qtymin"):
        raise HqPoError("missing", "ชนิดการดำเนินการไม่ถูกต้อง")
    now = datetime.now(timezone.utc).isoformat()
    row = {
        "acted_at": now,
        "action": kind,
        "bcode": code,
        "iclow_id": int(iclow_id) if iclow_id else None,
        "line_user_id": (str(line_user_id or "").strip() or None),
        "display_name": (str(display_name or "").strip() or None),
        "source": (str(source or "hq-po").strip() or "hq-po")[:40],
        "before": before or {},
        "after": after or {},
    }
    return _first(_table(client, "waiting_action_audit").insert(row).execute()) or row


def list_waiting_action_audit(
    client: Client,
    *,
    bcode: str,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Newest-first audit rows for one product code."""
    code = str(bcode or "").strip()
    if not code:
        return []
    cap = max(1, min(int(limit or 100), 500))
    return _rows(
        _table(client, "waiting_action_audit")
        .select(
            "audit_id,acted_at,action,bcode,iclow_id,line_user_id,display_name,source,before,after"
        )
        .eq("bcode", code)
        .order("acted_at", desc=True)
        .limit(cap)
        .execute()
    )


def list_dismiss_waiting_actions_by_bcodes(
    client: Client,
    *,
    bcodes: list[str],
) -> dict[str, list[str]]:
    """Batch-load dismiss_waiting actions for track-list status (avoids N+1).

    Detail views still use ``list_waiting_action_audit`` for the full trail.
    """
    codes: list[str] = []
    seen: set[str] = set()
    for raw in bcodes:
        code = str(raw or "").strip()
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    if not codes:
        return {}
    out: dict[str, list[str]] = {c: [] for c in codes}
    try:
        table = _table(client, "waiting_action_audit")
        for start in range(0, len(codes), 80):
            chunk = codes[start : start + 80]
            rows = _rows(
                table.select("bcode,action")
                .in_("bcode", chunk)
                .eq("action", "dismiss_waiting")
                .execute()
            )
            for row in rows:
                code = str(row.get("bcode") or "").strip()
                action = str(row.get("action") or "").strip()
                if code in out and action and action not in out[code]:
                    out[code].append(action)
    except Exception:
        return {c: [] for c in codes}
    return out


def token_hash(token: str) -> str:
    """SHA-256 hex of a share token. Only the hash is ever persisted."""
    import hashlib

    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _decode_share_pdf_bytes(raw: Any) -> bytes:
    """Decode PostgREST bytea (``\\x...`` hex) or legacy base64-in-bytea rows."""
    import base64

    if not raw:
        return b""
    if isinstance(raw, (bytes, bytearray, memoryview)):
        data = bytes(raw)
    else:
        text = str(raw).strip()
        if not text:
            return b""
        if text.startswith(("\\x", "\\X")):
            try:
                data = bytes.fromhex(text[2:])
            except ValueError:
                return b""
        else:
            try:
                data = base64.b64decode(text.encode("ascii"), validate=False)
            except Exception:
                return b""
    # Legacy rows saved plain base64 into a Postgres bytea column, which Postgres
    # stored as ASCII base64 bytes (e.g. b"JVBERi0x..." instead of b"%PDF-1...").
    # Unwrap those rows on read so already-shared links keep working.
    if data and not data.startswith(b"%PDF-"):
        try:
            unwrapped = base64.b64decode(data, validate=True)
            if unwrapped.startswith(b"%PDF-"):
                return unwrapped
        except Exception:
            pass
    return data


def save_share_link(
    client: Client,
    *,
    doc_kind: str,
    site: str,
    filename: str,
    pdf: bytes,
    variant: str = "simple",
    docno: str = "",
    created_by: str | None = None,
    ttl_s: float = 604800.0,
) -> tuple[str, str]:
    """Persist a PDF snapshot and return (token, expires_at_iso).

    The plaintext token is returned once; the row keeps only its
    SHA-256 hash so a leaked DB row cannot be replayed as a link.
    """
    import secrets
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=max(30.0, float(ttl_s)))
    token = secrets.token_urlsafe(32)
    row = {
        "token_hash": token_hash(token),
        "doc_kind": doc_kind,
        "site": site,
        "filename": filename,
        # Postgres bytea input over PostgREST expects \x<hex> format.
        "pdf_bytes": "\\x" + bytes(pdf).hex(),
        "content_type": "application/pdf",
        "variant": variant or "simple",
        "docno": (docno or "")[:80],
        "expires_at": expires.isoformat(),
        "created_by": (created_by or "")[:200] or None,
        "created_at": now.isoformat(),
    }
    _table(client, "share_links").insert(row).execute()
    return token, expires.isoformat()


def find_original_share_link(
    client: Client,
    *,
    doc_kind: str,
    site: str,
    docno: str,
    variant: str | None = None,
) -> dict | None:
    """Earliest stored PDF for a saved PO, including expired or revoked rows.

    Staff history must reopen the original bytes after the public share TTL.
    Prefer the แบบย่อ snapshot when both variants exist.
    """
    key = (docno or "").strip()
    if not key:
        return None
    wanted = (variant or "").strip().lower()
    query = (
        _table(client, "share_links")
        .select(
            "link_id,doc_kind,site,filename,pdf_bytes,content_type,"
            "variant,docno,expires_at,revoked_at,created_at"
        )
        .eq("doc_kind", doc_kind)
        .eq("site", (site or "").strip() or "HQ")
        .eq("docno", key[:80])
        .order("created_at", desc=False)
        .limit(20)
    )
    rows = _rows(query.execute())
    if not rows:
        return None
    if wanted in {"simple", "full"}:
        matched = [row for row in rows if (row.get("variant") or "simple") == wanted]
        if matched:
            rows = matched
    else:
        simple = [row for row in rows if (row.get("variant") or "simple") == "simple"]
        if simple:
            rows = simple
    row = dict(rows[0])
    row["pdf"] = _decode_share_pdf_bytes(row.get("pdf_bytes"))
    if not row["pdf"]:
        return None
    return row


def find_active_share_link(
    client: Client,
    *,
    doc_kind: str,
    site: str,
    docno: str,
    variant: str = "simple",
) -> dict | None:
    """Latest live share row for a saved PO (docno required). No plaintext token."""
    key = (docno or "").strip()
    if not key:
        return None
    now = datetime.now(timezone.utc).isoformat()
    row = _first(
        _table(client, "share_links")
        .select(
            "link_id,token_hash,doc_kind,site,filename,content_type,"
            "variant,docno,expires_at,revoked_at,created_at"
        )
        .eq("doc_kind", doc_kind)
        .eq("site", (site or "").strip() or "HQ")
        .eq("docno", key[:80])
        .eq("variant", (variant or "simple").strip() or "simple")
        .is_("revoked_at", "null")
        .gt("expires_at", now)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    return row


def rotate_share_link_token(
    client: Client,
    link_id: str,
    *,
    ttl_s: float = 604800.0,
) -> tuple[str, str]:
    """Issue a new token for an existing PDF row (same bytes). Returns (token, expires_at)."""
    import secrets
    from datetime import timedelta

    lid = (link_id or "").strip()
    if not lid:
        raise ValueError("link_id required")
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=max(30.0, float(ttl_s)))
    token = secrets.token_urlsafe(32)
    updated = _rows(
        _table(client, "share_links")
        .update(
            {
                "token_hash": token_hash(token),
                "expires_at": expires.isoformat(),
                "revoked_at": None,
            }
        )
        .eq("link_id", lid)
        .execute()
    )
    if not updated:
        raise LookupError("share link not found")
    return token, expires.isoformat()


def get_share_link(client: Client, token: str) -> dict | None:
    """Return a live (non-expired, non-revoked) share row, else None."""
    from datetime import datetime as _dt

    key = (token or "").strip()
    if not key:
        return None
    row = _first(
        _table(client, "share_links")
        .select(
            "link_id,token_hash,doc_kind,site,filename,pdf_bytes,content_type,"
            "variant,docno,expires_at,revoked_at,created_at"
        )
        .eq("token_hash", token_hash(key))
        .limit(1)
        .execute()
    )
    if not row:
        return None
    if row.get("revoked_at"):
        return None
    expires_raw = str(row.get("expires_at") or "")
    try:
        expires = _dt.fromisoformat(expires_raw.replace("Z", "+00:00"))
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= datetime.now(timezone.utc):
            return None
    except ValueError:
        return None
    row["pdf"] = _decode_share_pdf_bytes(row.get("pdf_bytes"))
    return row


def revoke_share_link(client: Client, token: str) -> bool:
    """Mark a share link revoked. Idempotent: True when a row was found."""
    key = (token or "").strip()
    if not key:
        return False
    updated = _rows(
        _table(client, "share_links")
        .update({"revoked_at": datetime.now(timezone.utc).isoformat()})
        .eq("token_hash", token_hash(key))
        .is_("revoked_at", "null")
        .execute()
    )
    if updated:
        return True
    # Already revoked (or deleted) — still a reversible 'not found' is
    # fine for idempotent revoke.
    existing = _first(
        _table(client, "share_links")
        .select("token_hash")
        .eq("token_hash", token_hash(key))
        .limit(1)
        .execute()
    )
    return bool(existing)


def prune_expired_share_links(client: Client, *, older_than_days: int = 30) -> None:
    """Best-effort cleanup of long-expired draft rows. Never raises.

    Saved PO snapshots (non-empty docno) stay so ประวัติ can reopen the
    original PDF after the public share link expires.
    """
    from datetime import timedelta as _td

    cutoff = (datetime.now(timezone.utc) - _td(days=max(1, int(older_than_days)))).isoformat()
    try:
        _table(client, "share_links").delete().eq("docno", "").lt(
            "expires_at", cutoff
        ).execute()
    except Exception:
        pass
