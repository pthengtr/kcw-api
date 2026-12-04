"""Barcode sticker helpers for HQ receive — reuse transfer TSPL renderer, site=HQ."""

from __future__ import annotations

import base64
import uuid
from typing import Any

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError
from src.transfer.parts9 import fetch_sticker_catalog
from src.transfer.sticker import (
    PRINTER_PORT,
    build_batch_tspl,
    clamp_sticker_qty,
    count_copies,
    is_lan_printer_host,
    normalize_printer_model,
    render_label_png,
    resolve_sticker_labels,
    send_tspl,
    sticker_config_payload,
    validate_batch,
)

_MEMORY_JOBS: list[dict[str, Any]] = []


def _stock_check_printer() -> tuple[str, str, int | None]:
    """LAN printer configured for the stock-check service (model, host, port)."""
    try:
        from src.stock_check.config import get_stock_check_settings

        sc = get_stock_check_settings()
        return (
            (sc.stock_check_sticker_printer_model or "").strip(),
            (sc.stock_check_sticker_printer_host or "").strip(),
            int(sc.stock_check_sticker_printer_port or 0) or None,
        )
    except Exception:
        return "", "", None


def resolve_printer(model: str = "", host: str = "") -> tuple[str, str, int]:
    """Effective (model, host, port): request > HQ_RECEIVE_* > STOCK_CHECK_STICKER_* > defaults.

    The stock-check LAN printer is reused so staff need not re-enter the IP.
    """
    settings = get_hq_receive_settings()
    sc_model, sc_host, sc_port = _stock_check_printer()
    hq_host = (settings.hq_receive_sticker_printer_host or "").strip()
    eff_host = (host or hq_host or sc_host).strip()
    eff_model = normalize_printer_model(
        model or settings.hq_receive_sticker_printer_model or sc_model or "te310"
    )
    if eff_host and not hq_host and eff_host == sc_host and sc_port:
        port = sc_port
    else:
        port = _printer_port()
    return eff_model, eff_host, port


def config_payload() -> dict[str, Any]:
    model, host, _port = resolve_printer()
    return sticker_config_payload(model=model, host=host)


def _labels_from_lines(lines: list[dict[str, Any]]):
    catalog = fetch_sticker_catalog(
        [str(ln.get("bcode") or "") for ln in lines],
        site="hq",
    )
    return resolve_sticker_labels(lines, catalog, site="hq")


def preview(lines: list[dict[str, Any]], *, printer_model: str = "", all_previews: bool = False) -> dict[str, Any]:
    if not lines:
        raise HqReceiveError("empty_stickers", "ยังไม่ได้เลือกสินค้าสำหรับสติ๊กเกอร์")
    labels = _labels_from_lines(lines)
    problem = validate_batch(labels)
    if problem and not labels:
        raise HqReceiveError("sticker_invalid", problem)
    model, _host, _port = resolve_printer(printer_model)
    label_payloads = []
    preview_b64 = ""
    for i, label in enumerate(labels):
        row = label.as_preview_dict()
        if all_previews or i == 0:
            png_b64 = base64.standard_b64encode(
                render_label_png(label, printer_model=model)
            ).decode("ascii")
            row["preview_png_b64"] = png_b64
            if i == 0:
                preview_b64 = png_b64
        label_payloads.append(row)
    return {
        "printer_model": model,
        "copies": count_copies(labels),
        "labels": label_payloads,
        "preview_png_b64": preview_b64,
    }


def _printer_port() -> int:
    """Share the transfer service printer port (TRANSFER_STICKER_PRINTER_PORT, default 9100)."""
    try:
        from src.transfer.config import get_transfer_settings

        return int(get_transfer_settings().transfer_sticker_printer_port or PRINTER_PORT)
    except Exception:
        return PRINTER_PORT


def _record_job(job: dict[str, Any]) -> None:
    _MEMORY_JOBS.insert(0, job)
    try:
        from src.hq_receive import db as receive_db

        receive_db.save_print_job(job)
    except Exception:
        job["_storage"] = "memory"


def _build_jobs(
    lines: list[dict[str, Any]],
    *,
    labels_copies: int,
    base: dict[str, Any],
    receipt_id: str | None,
    pimas_billno: str | None,
) -> list[dict[str, Any]]:
    """One print job per source bill, holding only the lines actually printed for it.

    Lines may carry their own ``receipt_id`` / ``pimas_billno`` (multi-bill print);
    lines without one fall back to the request-level bill.
    """
    groups: dict[str, dict[str, Any]] = {}
    for ln in lines:
        rid = str(ln.get("receipt_id") or receipt_id or "").strip()
        bill = ln.get("pimas_billno") or (pimas_billno if not ln.get("receipt_id") else None)
        g = groups.setdefault(
            rid, {"receipt_id": rid or None, "pimas_billno": bill or None, "lines": [], "copies": 0}
        )
        if not g["pimas_billno"] and bill:
            g["pimas_billno"] = bill
        qty = int(ln.get("qty") or 1)
        g["lines"].append({"bcode": str(ln.get("bcode") or ""), "qty": qty})
        g["copies"] += clamp_sticker_qty(qty)
    out: list[dict[str, Any]] = []
    for g in groups.values():
        out.append({
            "job_id": str(uuid.uuid4()),
            "receipt_id": g["receipt_id"],
            "pimas_billno": g["pimas_billno"],
            **base,
            "copies": labels_copies if len(groups) == 1 else g["copies"],
            "lines": g["lines"],
        })
    return out


def print_or_download(
    lines: list[dict[str, Any]],
    *,
    action: str = "download",
    printer_model: str = "",
    printer_host: str = "",
    receipt_id: str | None = None,
    pimas_billno: str | None = None,
    actor: str = "",
) -> dict[str, Any]:
    if not lines:
        raise HqReceiveError("empty_stickers", "ยังไม่ได้เลือกสินค้าสำหรับสติ๊กเกอร์")
    labels = _labels_from_lines(lines)
    problem = validate_batch(labels)
    if problem:
        raise HqReceiveError("sticker_invalid", problem)
    model, host, port = resolve_printer(printer_model, printer_host)
    payload = build_batch_tspl(labels, printer_model=model)
    copies = count_copies(labels)
    act = (action or "download").strip().lower()

    jobs = _build_jobs(
        lines,
        labels_copies=copies,
        base={
            "printer_model": model,
            "printer_host": host,
            "action": act,
            "created_by": actor,
        },
        receipt_id=receipt_id,
        pimas_billno=pimas_billno,
    )
    job = jobs[0]
    if act == "download":
        for j in jobs:
            _record_job(j)
        name = pimas_billno or receipt_id or ("multi" if len(jobs) > 1 else "stickers")
        return {
            "job": job,
            "jobs": jobs,
            "download": True,
            "prn_b64": base64.standard_b64encode(payload).decode("ascii"),
            "filename": f"kcw-hq-receive-{name}.prn",
            "copies": copies,
        }

    if not host:
        raise HqReceiveError(
            "need_host",
            "ยังไม่ได้ตั้งค่า IP เครื่องพิมพ์ — กรอก LAN หรือดาวน์โหลดไฟล์ .prn",
        )
    if not is_lan_printer_host(host):
        raise HqReceiveError("bad_host", "IP เครื่องพิมพ์ต้องอยู่ในวง LAN / Tailscale")
    try:
        # Same signature/port as the transfer service: send_tspl(payload, host=, port=).
        send_tspl(payload, host=host, port=port)
    except OSError as exc:
        raise HqReceiveError(
            "print_failed",
            f"ส่งไปเครื่องพิมพ์ไม่สำเร็จ ({host}:{port}): {exc}",
        ) from exc
    except ValueError as exc:
        raise HqReceiveError("print_failed", f"พิมพ์ไม่สำเร็จ: {exc}") from exc
    # Only record the job (which drives the "รอเก็บ" status) once the printer accepted it.
    for j in jobs:
        _record_job(j)
    return {"job": job, "jobs": jobs, "printed": True, "host": host, "port": port, "copies": copies}


def list_jobs(*, receipt_id: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
    rid = (receipt_id or "").strip()
    rows = list(_MEMORY_JOBS)
    try:
        from src.hq_receive import db as receive_db

        db_rows = receive_db.list_print_jobs(receipt_id=rid or None, limit=limit)
        if db_rows:
            return db_rows
    except Exception:
        pass
    if rid:
        rows = [j for j in rows if str(j.get("receipt_id") or "") == rid]
    return rows[:limit]
