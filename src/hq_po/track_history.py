"""Read-only purchase-order lifecycle tracking for the ประวัติ tab.

Reconstructs ordered / received / open qty from hq_po + hq_receive + PARTS9
ICLOW. Does not write ICLOW, stock, or po_line_ledger (ledger is empty today
and remains optional when a row exists).
"""

from __future__ import annotations

import threading
import time
from datetime import date, datetime, timezone
from typing import Any

from src.hq_po.db import (
    get_hq_po_supabase_client,
    list_dismiss_waiting_actions_by_bcodes,
    list_waiting_action_audit,
    search_track_po_lines,
)
from src.hq_po.guards import HqPoError
from src.hq_po.iclow_read import fetch_iclow_by_ids, fetch_vendor_names, search_waiting_rows

STATUS_WAITING = "waiting"
STATUS_OPEN = "open"
STATUS_PARTIAL = "partial"
STATUS_RECEIVED = "received"
STATUS_CLOSED = "closed"
STATUS_CANCELED = "canceled"
STATUS_DISMISSED = "dismissed"
STATUS_UNKNOWN = "unknown"

STATUS_LABELS = {
    STATUS_WAITING: "รอสั่ง",
    STATUS_OPEN: "ค้างรับ",
    STATUS_PARTIAL: "รับบางส่วน",
    STATUS_RECEIVED: "รับครบ",
    STATUS_CLOSED: "ปิดค้างรับ",
    STATUS_CANCELED: "ยกเลิก",
    STATUS_DISMISSED: "นำออก",
    STATUS_UNKNOWN: "ไม่ทราบสถานะ",
}

_STATUS_FILTERS = frozenset(STATUS_LABELS)


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _mtp(value: Any) -> float:
    n = _num(value)
    return n if n > 0 else 1.0


def _primary(qty: Any, mtp: Any = 1) -> float:
    return _num(qty) * _mtp(mtp)


def _day(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    return text[:10]


def _parse_day(value: Any) -> date | None:
    text = _day(value)
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _days_between(start: Any, end: date | None = None) -> int | None:
    a = _parse_day(start)
    if not a:
        return None
    b = end or datetime.now(timezone.utc).astimezone().date()
    return max(0, (b - a).days)


def _flag(value: Any) -> str:
    return str(value or "").strip().upper()


def receive_lines_for_iclows(iclow_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Confirmed hq_receive lines keyed by ICLOW id (read-only)."""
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
    if not ids:
        return {}
    try:
        client = get_hq_po_supabase_client()
    except Exception:
        return {}
    out: dict[int, list[dict[str, Any]]] = {i: [] for i in ids}
    try:
        table = client.schema("hq_receive").from_("lines")
        for start in range(0, len(ids), 80):
            chunk = ids[start : start + 80]
            lines = [
                dict(row)
                for row in (
                    table.select(
                        "line_id,receipt_id,iclow_id,bcode,received_qty,bill_qty,qty,ui,mtp,"
                        "po_docno,po_close_remaining,status"
                    )
                    .in_("iclow_id", chunk)
                    .execute()
                    .data
                    or []
                )
            ]
            if not lines:
                continue
            receipt_ids = list(
                {str(row.get("receipt_id") or "").strip() for row in lines if row.get("receipt_id")}
            )
            receipts: dict[str, dict[str, Any]] = {}
            if receipt_ids:
                for r_start in range(0, len(receipt_ids), 80):
                    r_chunk = receipt_ids[r_start : r_start + 80]
                    for row in (
                        client.schema("hq_receive")
                        .from_("receipts")
                        .select(
                            "receipt_id,status,vendor_billno,pimas_billno,kcw_billno,"
                            "receiver,receive_date,confirmed_at,vendor_acctno,vendor_name"
                        )
                        .in_("receipt_id", r_chunk)
                        .execute()
                        .data
                        or []
                    ):
                        rid = str(row.get("receipt_id") or "").strip()
                        if rid:
                            receipts[rid] = dict(row)
            for line in lines:
                receipt = receipts.get(str(line.get("receipt_id") or "").strip()) or {}
                status = str(receipt.get("status") or "").strip().lower()
                if status not in ("confirmed", "editing", "confirming"):
                    continue
                if str(line.get("status") or "").strip().lower() == "hold":
                    continue
                try:
                    iclow_id = int(line.get("iclow_id"))
                except (TypeError, ValueError):
                    continue
                out.setdefault(iclow_id, []).append(
                    {
                        "receipt_id": line.get("receipt_id"),
                        "vendor_billno": receipt.get("vendor_billno"),
                        "pimas_billno": receipt.get("pimas_billno"),
                        "kcw_billno": receipt.get("kcw_billno"),
                        "receiver": receipt.get("receiver"),
                        "receive_date": _day(receipt.get("receive_date") or receipt.get("confirmed_at")),
                        "confirmed_at": receipt.get("confirmed_at"),
                        "received_qty": _num(line.get("received_qty") if line.get("received_qty") is not None else line.get("qty")),
                        "mtp": _mtp(line.get("mtp")),
                        "ui": str(line.get("ui") or "").strip(),
                        "po_close_remaining": bool(line.get("po_close_remaining")),
                        "po_docno": str(line.get("po_docno") or "").strip(),
                    }
                )
    except Exception:
        return {i: [] for i in ids}
    for rows in out.values():
        rows.sort(key=lambda r: (str(r.get("receive_date") or ""), str(r.get("confirmed_at") or "")))
    return out


def ledger_for_iclows(iclow_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Optional po_line_ledger rows (often empty). Never required for tracking."""
    ids = [int(i) for i in iclow_ids if int(i or 0) > 0]
    if not ids:
        return {}
    try:
        client = get_hq_po_supabase_client()
        rows = (
            client.schema("hq_receive")
            .from_("po_line_ledger")
            .select("*")
            .in_("iclow_id", ids[:200])
            .execute()
            .data
            or []
        )
    except Exception:
        return {}
    out: dict[int, dict[str, Any]] = {}
    for row in rows:
        try:
            out[int(row["iclow_id"])] = dict(row)
        except (TypeError, ValueError, KeyError):
            continue
    return out


def derive_status(
    *,
    iclow: dict[str, Any] | None,
    ordered_qty: float,
    received_qty: float,
    open_qty: float,
    close_remaining: bool,
    po_canceled: bool,
    cancel_reason: str | None,
    audit_actions: list[str] | None = None,
) -> str:
    """Map live flags + reconstructed qty to a track status.

    ``unknown`` is reserved for missing ICLOW and is never folded into ค้างรับ.
    """
    actions = set(audit_actions or [])
    if "dismiss_waiting" in actions and (not iclow or _flag(iclow.get("ordered")) != "Y"):
        return STATUS_DISMISSED

    if iclow is None:
        if po_canceled or cancel_reason:
            if (cancel_reason or "") == "dropped" or received_qty > 0:
                return STATUS_DISMISSED if (cancel_reason or "") == "dropped" else STATUS_CANCELED
            return STATUS_CANCELED
        if ordered_qty > 0:
            return STATUS_UNKNOWN
        return STATUS_UNKNOWN

    canceled = _flag(iclow.get("canceled")) == "Y"
    ordered = _flag(iclow.get("ordered")) == "Y"
    received = _flag(iclow.get("received")) == "Y"

    if not ordered and not received:
        if canceled:
            if "dismiss_waiting" in actions:
                return STATUS_DISMISSED
            return STATUS_CANCELED
        return STATUS_WAITING

    if close_remaining or (received and received_qty + 1e-9 < ordered_qty and ordered_qty > 0):
        return STATUS_CLOSED

    if received:
        return STATUS_RECEIVED

    if canceled:
        if (cancel_reason or "") == "dropped" or received_qty > 0:
            return STATUS_DISMISSED
        return STATUS_CANCELED

    if po_canceled and not ordered:
        return STATUS_CANCELED

    if received_qty > 0 and open_qty > 0:
        return STATUS_PARTIAL

    if ordered and not received and not canceled:
        if received_qty > 0:
            return STATUS_PARTIAL
        return STATUS_OPEN

    return STATUS_UNKNOWN


def build_track_row(
    *,
    po_line: dict[str, Any] | None = None,
    order: dict[str, Any] | None = None,
    iclow: dict[str, Any] | None = None,
    receives: list[dict[str, Any]] | None = None,
    ledger: dict[str, Any] | None = None,
    audit_actions: list[str] | None = None,
    vendor_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    order = order or {}
    po_line = po_line or {}
    receives = list(receives or [])
    ledger = ledger or {}
    names = vendor_names or {}

    iclow_id = 0
    for raw in (po_line.get("iclow_id"), (iclow or {}).get("iclow_id")):
        try:
            iclow_id = int(raw)
            if iclow_id > 0:
                break
        except (TypeError, ValueError):
            continue

    bcode = str(po_line.get("bcode") or (iclow or {}).get("bcode") or "").strip()
    descr = str(po_line.get("descr") or (iclow or {}).get("descr") or "").strip()
    ui = str(po_line.get("ui") or (iclow or {}).get("ui") or "").strip()
    po_mtp = _mtp((iclow or {}).get("mtp") or 1)

    ordered_orig = _num(ledger.get("ordered_orig_qty"))
    if ordered_orig <= 0:
        ordered_orig = _num(po_line.get("qty"))
    if ordered_orig <= 0 and iclow and _flag(iclow.get("ordered")) == "Y":
        # Never partially received yet — ICLOW still holds the ordered qty.
        if not receives:
            ordered_orig = _num(iclow.get("qty"))

    recv_primary = _num(ledger.get("received_cum_qty"))
    close_remaining = bool(ledger.get("closed_reason") or ledger.get("closed_at"))
    if receives:
        recv_primary = 0.0
        close_remaining = False
        for row in receives:
            recv_primary += _primary(row.get("received_qty"), row.get("mtp"))
            if row.get("po_close_remaining"):
                close_remaining = True
    # Express received in the PO / ICLOW unit (ลัง stays ลัง).
    received_qty = recv_primary / po_mtp if po_mtp else recv_primary

    # PARTS9 may show RECEIVED without an hq_receive overlay (legacy). Do not
    # call that ปิดค้างรับ — treat as รับครบ using the ordered qty.
    iclow_received = bool(iclow) and _flag(iclow.get("received")) == "Y"
    if iclow_received and received_qty <= 0 and ordered_orig > 0 and not close_remaining:
        received_qty = ordered_orig

    if iclow and _flag(iclow.get("received")) != "Y" and _flag(iclow.get("canceled")) != "Y":
        open_qty = _num(iclow.get("qty"))
    elif ordered_orig > 0:
        open_qty = max(0.0, ordered_orig - received_qty)
        if iclow_received and not close_remaining and received_qty + 1e-9 >= ordered_orig:
            open_qty = 0.0
        elif _flag((iclow or {}).get("canceled")) == "Y" and not close_remaining:
            open_qty = 0.0
    else:
        open_qty = 0.0

    if iclow is None and ordered_orig > 0 and not receives:
        open_qty = 0.0

    cancel_reason = str(order.get("cancel_reason") or "").strip() or None
    po_canceled = str(order.get("status") or "").strip().lower() == "canceled" or bool(
        po_line.get("canceled_at")
    )
    status = derive_status(
        iclow=iclow,
        ordered_qty=ordered_orig,
        received_qty=received_qty,
        open_qty=open_qty,
        close_remaining=close_remaining,
        po_canceled=po_canceled,
        cancel_reason=cancel_reason,
        audit_actions=audit_actions,
    )

    vendor = str(
        order.get("vendor_acctno") or (iclow or {}).get("vendor") or ""
    ).strip()
    vendor_name = str(order.get("vendor_name") or names.get(vendor) or "").strip()
    docno = str(order.get("docno") or (iclow or {}).get("docno") or "").strip()
    waiting_at = _day((iclow or {}).get("billdate"))
    ordered_at = _day(order.get("ordered_at") or (iclow or {}).get("docdate"))
    last_receive = receives[-1] if receives else None

    outstanding_days = None
    if status in (STATUS_OPEN, STATUS_PARTIAL, STATUS_WAITING):
        outstanding_days = _days_between(ordered_at or waiting_at)

    return {
        "iclow_id": iclow_id or None,
        "bcode": bcode,
        "descr": descr,
        "ui": ui,
        "status": status,
        "status_label": STATUS_LABELS.get(status, status),
        "vendor_acctno": vendor,
        "vendor_name": vendor_name,
        "docno": docno,
        "ordered_by": str(order.get("ordered_by") or "").strip() or None,
        "waiting_at": waiting_at,
        "ordered_at": ordered_at,
        "ordered_qty": ordered_orig,
        "received_qty": round(received_qty, 4),
        "open_qty": round(open_qty, 4),
        "outstanding_days": outstanding_days,
        "receive_date": (last_receive or {}).get("receive_date"),
        "receiver": (last_receive or {}).get("receiver"),
        "receive_billno": (last_receive or {}).get("vendor_billno")
        or (last_receive or {}).get("pimas_billno")
        or (iclow or {}).get("rcvdno")
        or None,
        "receives": receives,
        "po_line_id": po_line.get("line_id"),
        "order_id": order.get("order_id") or po_line.get("order_id"),
        "order_status": order.get("status"),
        "cancel_reason": cancel_reason,
        "ledger_used": bool(ledger.get("iclow_id")),
    }


def build_timeline(row: dict[str, Any], *, audits: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Chronological lifecycle events for one track row."""
    events: list[dict[str, Any]] = []
    if row.get("waiting_at"):
        events.append(
            {
                "at": row["waiting_at"],
                "kind": "waiting",
                "label": "รอสั่ง",
                "detail": f"ขึ้นรายการรอสั่ง · {row.get('bcode') or ''}".strip(),
            }
        )
    if row.get("ordered_at") or row.get("docno"):
        who = row.get("ordered_by") or "—"
        events.append(
            {
                "at": row.get("ordered_at") or row.get("waiting_at"),
                "kind": "ordered",
                "label": "สั่งซื้อ",
                "detail": f"PO {row.get('docno') or '—'} · ผู้สั่ง {who} · เจ้าหนี้ {row.get('vendor_name') or row.get('vendor_acctno') or '—'}",
            }
        )
    for recv in row.get("receives") or []:
        bill = recv.get("vendor_billno") or recv.get("pimas_billno") or recv.get("kcw_billno") or "—"
        qty = _num(recv.get("received_qty"))
        ui = recv.get("ui") or row.get("ui") or ""
        close = " · ปิดค้างรับ" if recv.get("po_close_remaining") else ""
        events.append(
            {
                "at": recv.get("receive_date") or _day(recv.get("confirmed_at")),
                "kind": "receive",
                "label": "รับสินค้า",
                "detail": f"บิล {bill} · ผู้รับ {recv.get('receiver') or '—'} · จำนวน {qty:g}{(' ' + ui) if ui else ''}{close}",
            }
        )
    status = row.get("status")
    if status == STATUS_CLOSED:
        events.append(
            {
                "at": row.get("receive_date") or row.get("ordered_at"),
                "kind": "closed",
                "label": "ปิดค้างรับ",
                "detail": "ปิดยอดค้างรับที่เหลือ",
            }
        )
    if status == STATUS_CANCELED:
        events.append(
            {
                "at": row.get("ordered_at"),
                "kind": "canceled",
                "label": "ยกเลิก",
                "detail": row.get("cancel_reason") or "ยกเลิกรายการ",
            }
        )
    if status == STATUS_DISMISSED:
        events.append(
            {
                "at": row.get("ordered_at") or row.get("waiting_at"),
                "kind": "dismissed",
                "label": "นำออก",
                "detail": "นำออกจากรายการ",
            }
        )
    for audit in audits or []:
        action = str(audit.get("action") or "").strip()
        label = {
            "dismiss_waiting": "นำออกจากรอสั่ง",
            "cancel_waiting": "ยกเลิกรอสั่ง",
            "edit_qtymin": "แก้ไขค่า L",
        }.get(action, action)
        events.append(
            {
                "at": _day(audit.get("acted_at")) or str(audit.get("acted_at") or "")[:19],
                "kind": "audit",
                "label": label,
                "detail": f"{audit.get('display_name') or audit.get('line_user_id') or '—'} · admin audit",
                "admin_only": True,
                "audit": audit,
            }
        )
    kind_order = {
        "waiting": 0,
        "ordered": 1,
        "receive": 2,
        "closed": 3,
        "canceled": 4,
        "dismissed": 5,
        "audit": 6,
    }
    events.sort(
        key=lambda e: (
            str(e.get("at") or ""),
            kind_order.get(str(e.get("kind") or ""), 9),
            str(e.get("label") or ""),
        )
    )
    return events


def _status_wanted(raw: str | None) -> set[str] | None:
    text = str(raw or "").strip()
    if not text or text.lower() in ("all", "*"):
        return None
    wanted: set[str] = set()
    for part in text.replace("|", ",").split(","):
        key = part.strip().lower()
        if not key:
            continue
        if key in _STATUS_FILTERS:
            wanted.add(key)
            continue
        for code, label in STATUS_LABELS.items():
            if key == label or key == code:
                wanted.add(code)
                break
    return wanted or None


_PAGE_SIZES = frozenset({25, 50, 100})
_CANDIDATE_FETCH = 5000
_TRACK_CACHE_TTL_SEC = 20.0
_TRACK_CACHE_MAX = 32
_track_cache_lock = threading.Lock()
_track_cache: dict[str, tuple[float, list[dict[str, Any]], bool]] = {}


def _page_size(page_size: int | None, limit: int | None) -> int:
    """Accept 25/50/100; ``limit`` remains an alias for older callers."""
    raw = page_size if page_size is not None else limit
    try:
        size = int(raw if raw is not None else 50)
    except (TypeError, ValueError):
        size = 50
    if size in _PAGE_SIZES:
        return size
    if size <= 25:
        return 25
    if size <= 50:
        return 50
    return 100


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in ("1", "true", "yes", "y", "on")


def _track_cache_key(
    *,
    q: str,
    bcode: str,
    vendor: str,
    docno: str,
    status: str,
    date_from: str,
    date_to: str,
    include_waiting: bool,
) -> str:
    return "|".join(
        [
            str(q or "").strip().lower(),
            str(bcode or "").strip().lower(),
            str(vendor or "").strip().lower(),
            str(docno or "").strip().lower(),
            str(status or "").strip().lower(),
            str(date_from or "").strip()[:10],
            str(date_to or "").strip()[:10],
            "1" if include_waiting else "0",
        ]
    )


def _track_cache_get(key: str) -> tuple[list[dict[str, Any]], bool] | None:
    now = time.monotonic()
    with _track_cache_lock:
        hit = _track_cache.get(key)
        if not hit:
            return None
        ts, items, truncated = hit
        if now - ts > _TRACK_CACHE_TTL_SEC:
            _track_cache.pop(key, None)
            return None
        return items, truncated


def _track_cache_set(key: str, items: list[dict[str, Any]], truncated: bool) -> None:
    now = time.monotonic()
    with _track_cache_lock:
        if len(_track_cache) >= _TRACK_CACHE_MAX:
            oldest_key = min(_track_cache.items(), key=lambda kv: kv[1][0])[0]
            _track_cache.pop(oldest_key, None)
        _track_cache[key] = (now, items, truncated)


def _track_cache_drop(key: str) -> None:
    with _track_cache_lock:
        _track_cache.pop(key, None)


def clear_track_search_cache() -> None:
    """Test helper: drop short-lived track list cache."""
    with _track_cache_lock:
        _track_cache.clear()


def _build_track_items(
    *,
    client: Any,
    q: str,
    bcode: str,
    vendor: str,
    docno: str,
    date_from: str,
    date_to: str,
    wanted: set[str] | None,
    include_waiting: bool,
) -> tuple[list[dict[str, Any]], bool]:
    """Fetch candidates with DB filters, enrich, status-filter, and sort."""
    need_po = wanted is None or any(
        s != STATUS_WAITING for s in wanted
    )
    # Pull a wide candidate window so status filters are not applied on a
    # truncated page-sized sample. Prefer DB date/vendor/text filters first.
    po_rows: list[dict[str, Any]] = []
    if need_po:
        po_rows = search_track_po_lines(
            client,
            q=q,
            bcode=bcode,
            vendor=vendor,
            docno=docno,
            date_from=date_from,
            date_to=date_to,
            limit=_CANDIDATE_FETCH,
        )

    need_waiting = include_waiting and (
        wanted is None
        or STATUS_WAITING in wanted
        or STATUS_DISMISSED in wanted
        or STATUS_CANCELED in wanted
    )
    waiting: list[dict[str, Any]] = []
    if need_waiting:
        try:
            waiting = search_waiting_rows(
                q=q,
                bcode=bcode or (q if q and q[:1].isdigit() else ""),
                vendor=vendor,
                date_from=date_from,
                date_to=date_to,
                limit=_CANDIDATE_FETCH,
            )
        except Exception:
            waiting = []

    truncated = len(po_rows) >= _CANDIDATE_FETCH or len(waiting) >= _CANDIDATE_FETCH

    po_iclow_ids: list[int] = []
    for row in po_rows:
        try:
            iclow_id = int(row.get("iclow_id"))
        except (TypeError, ValueError):
            continue
        if iclow_id > 0:
            po_iclow_ids.append(iclow_id)

    # Waiting rows already carry ICLOW fields; only refresh PO lines + overlays.
    live = fetch_iclow_by_ids(po_iclow_ids) if po_iclow_ids else {}
    receives = receive_lines_for_iclows(po_iclow_ids) if po_iclow_ids else {}
    ledgers = ledger_for_iclows(po_iclow_ids) if po_iclow_ids else {}

    vendors = [str(r.get("vendor_acctno") or "").strip() for r in po_rows] + [
        str(r.get("vendor") or "").strip() for r in waiting
    ]
    try:
        names = fetch_vendor_names(vendors)
    except Exception:
        names = {}

    # List view only needs dismiss_waiting to classify นำออก — batch, not N+1.
    need_audit = wanted is None or bool(
        wanted
        & {
            STATUS_DISMISSED,
            STATUS_WAITING,
            STATUS_CANCELED,
            STATUS_UNKNOWN,
        }
    )
    audit_by_bcode: dict[str, list[str]] = {}
    if need_audit:
        codes = [
            str(r.get("bcode") or "").strip()
            for r in po_rows + waiting
            if str(r.get("bcode") or "").strip()
        ]
        try:
            audit_by_bcode = list_dismiss_waiting_actions_by_bcodes(client, bcodes=codes)
        except Exception:
            audit_by_bcode = {}

    items: list[dict[str, Any]] = []
    seen_iclow: set[int] = set()

    for row in po_rows:
        try:
            iclow_id = int(row.get("iclow_id"))
        except (TypeError, ValueError):
            iclow_id = 0
        if iclow_id:
            seen_iclow.add(iclow_id)
        order = {
            "order_id": row.get("order_id"),
            "docno": row.get("docno"),
            "vendor_acctno": row.get("vendor_acctno"),
            "vendor_name": row.get("vendor_name"),
            "ordered_by": row.get("ordered_by"),
            "ordered_at": row.get("ordered_at"),
            "status": row.get("order_status"),
            "cancel_reason": row.get("cancel_reason"),
        }
        built = build_track_row(
            po_line=row,
            order=order,
            iclow=live.get(iclow_id) if iclow_id else None,
            receives=receives.get(iclow_id) if iclow_id else [],
            ledger=ledgers.get(iclow_id) if iclow_id else {},
            audit_actions=audit_by_bcode.get(str(row.get("bcode") or "").strip()),
            vendor_names=names,
        )
        if wanted and built["status"] not in wanted:
            continue
        items.append(built)

    for row in waiting:
        try:
            iclow_id = int(row.get("iclow_id"))
        except (TypeError, ValueError):
            continue
        if iclow_id in seen_iclow:
            continue
        built = build_track_row(
            iclow=row,
            receives=[],
            ledger={},
            audit_actions=audit_by_bcode.get(str(row.get("bcode") or "").strip()),
            vendor_names=names,
        )
        if date_from or date_to:
            day = _parse_day(built.get("waiting_at") or built.get("ordered_at"))
            if date_from and day and day < (_parse_day(date_from) or day):
                continue
            if date_to and day and day > (_parse_day(date_to) or day):
                continue
        if wanted and built["status"] not in wanted:
            continue
        needle = str(q or "").strip().lower()
        if needle:
            blob = " ".join(
                [
                    built.get("bcode") or "",
                    built.get("descr") or "",
                    built.get("docno") or "",
                    built.get("vendor_acctno") or "",
                    built.get("vendor_name") or "",
                ]
            ).lower()
            if needle not in blob and not (bcode or docno or vendor):
                continue
        items.append(built)

    items.sort(
        key=lambda r: (
            str(r.get("ordered_at") or r.get("waiting_at") or ""),
            str(r.get("docno") or ""),
            str(r.get("bcode") or ""),
            int(r.get("iclow_id") or 0),
        ),
        reverse=True,
    )
    return items, truncated


def track_search_payload(
    *,
    q: str = "",
    bcode: str = "",
    vendor: str = "",
    docno: str = "",
    status: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int | None = None,
    page: int = 1,
    page_size: int | None = None,
    include_waiting: bool = True,
    refresh: bool | str = False,
) -> dict[str, Any]:
    """Search PO lifecycle rows beyond the สั่งแล้ว 80-PO window.

    Filters as much as possible in the DB, builds the filtered set, then slices
    for the page. A short TTL cache avoids rebuilding on page flips; pass
    ``refresh=true`` when filters change so PO/receive status stays current.
    """
    size = _page_size(page_size, limit)
    try:
        page_n = max(1, int(page or 1))
    except (TypeError, ValueError):
        page_n = 1
    wanted = _status_wanted(status)
    try:
        client = get_hq_po_supabase_client()
    except Exception as exc:
        raise HqPoError("supabase_missing", str(exc)) from exc

    cache_key = _track_cache_key(
        q=q,
        bcode=bcode,
        vendor=vendor,
        docno=docno,
        status=status,
        date_from=date_from,
        date_to=date_to,
        include_waiting=include_waiting,
    )
    do_refresh = _truthy(refresh)
    cached = None if do_refresh else _track_cache_get(cache_key)
    if cached is not None:
        items, truncated = cached
    else:
        if do_refresh:
            _track_cache_drop(cache_key)
        items, truncated = _build_track_items(
            client=client,
            q=q,
            bcode=bcode,
            vendor=vendor,
            docno=docno,
            date_from=date_from,
            date_to=date_to,
            wanted=wanted,
            include_waiting=include_waiting,
        )
        _track_cache_set(cache_key, items, truncated)

    total = len(items)
    pages = max(1, (total + size - 1) // size) if total else 1
    if page_n > pages:
        page_n = pages
    start = (page_n - 1) * size
    page_items = items[start : start + size]
    truncated_message = None
    if truncated:
        truncated_message = (
            f"แสดงผลจากตัวกรองสูงสุด {_CANDIDATE_FETCH:,} รายการ "
            "— อาจมีรายการเก่ากว่านี้ที่ยังไม่ถูกดึง กรุณาแคบช่วงวันที่หรือเงื่อนไขค้นหา"
        )
    return {
        "items": page_items,
        "count": total,
        "total": total,
        "page": page_n,
        "page_size": size,
        "pages": pages,
        "status_labels": STATUS_LABELS,
        "ledger_empty": not any(r.get("ledger_used") for r in page_items),
        "truncated": truncated,
        "candidate_cap": _CANDIDATE_FETCH,
        "truncated_message": truncated_message,
    }


def track_detail_payload(iclow_id: int, *, include_audit: bool = False) -> dict[str, Any]:
    """One ICLOW lifecycle row + timeline."""
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    if iclow_n <= 0:
        raise HqPoError("missing", "ไม่พบแถว ICLOW")

    try:
        client = get_hq_po_supabase_client()
    except Exception as exc:
        raise HqPoError("supabase_missing", str(exc)) from exc

    po_rows = search_track_po_lines(client, iclow_id=iclow_n, limit=5)
    po_line = po_rows[0] if po_rows else {}
    order = {
        "order_id": po_line.get("order_id"),
        "docno": po_line.get("docno"),
        "vendor_acctno": po_line.get("vendor_acctno"),
        "vendor_name": po_line.get("vendor_name"),
        "ordered_by": po_line.get("ordered_by"),
        "ordered_at": po_line.get("ordered_at"),
        "status": po_line.get("order_status"),
        "cancel_reason": po_line.get("cancel_reason"),
    } if po_line else {}

    live = fetch_iclow_by_ids([iclow_n]).get(iclow_n)
    if not live and not po_line:
        raise HqPoError("missing", f"ไม่พบ ICLOW {iclow_n}")

    receives = receive_lines_for_iclows([iclow_n]).get(iclow_n) or []
    ledger = ledger_for_iclows([iclow_n]).get(iclow_n) or {}
    bcode = str(po_line.get("bcode") or (live or {}).get("bcode") or "").strip()
    audits: list[dict[str, Any]] = []
    actions: list[str] = []
    if bcode:
        try:
            audits = list_waiting_action_audit(client, bcode=bcode, limit=50)
            actions = [str(a.get("action") or "") for a in audits]
        except Exception:
            audits = []
    try:
        names = fetch_vendor_names(
            [str(order.get("vendor_acctno") or (live or {}).get("vendor") or "")]
        )
    except Exception:
        names = {}

    row = build_track_row(
        po_line=po_line,
        order=order,
        iclow=live,
        receives=receives,
        ledger=ledger,
        audit_actions=actions,
        vendor_names=names,
    )
    timeline = build_timeline(row, audits=audits if include_audit else None)
    if not include_audit:
        timeline = [e for e in timeline if not e.get("admin_only")]
    return {
        "item": row,
        "timeline": timeline,
        "audits": audits if include_audit else [],
        "status_labels": STATUS_LABELS,
    }
