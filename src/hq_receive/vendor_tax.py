"""Vendor tax identity for HQ purchase documents.

Contract: docs/hq-receive-tax-identity.md. The registry is read by the bill's own
creditor code only (never a shared-PO or VAT-pair code). The snapshot lives in the
PIMAS columns native PARTS9 uses: ACCTNAME (with head office/branch), ADDR1/ADDR2
and ``##<tax id>`` in REMARKS.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

from sqlalchemy import text

from src.hq_receive.legacy_text import (
    ACCTNAME_LEN,
    clean_text,
    normalize_tax_id,
    parse_tax_id_from_remarks,
    tax_id_checksum_ok,
)

logger = logging.getLogger(__name__)

ADDR_LEN = 60

_HEAD = r"สำนักงานใหญ่|สํานักงานใหญ่|สนญ\.?|head\s*office"
_BRANCH = r"(?:สาขา|branch)\s*(?:ที่|no\.?)?\s*:?\s*([0-9]{1,5})(?![0-9])"
_MARK = re.compile(rf"\(\s*HO\s*\)|\(?\s*(?:{_HEAD}|{_BRANCH})\s*\)?", re.IGNORECASE)

APMAS_TAX_SQL = """
    SELECT LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
           LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME,
           LTRIM(RTRIM(COALESCE(ADDR1,''))) AS ADDR1,
           LTRIM(RTRIM(COALESCE(ADDR2,''))) AS ADDR2,
           LTRIM(RTRIM(COALESCE(MOBILE,''))) AS MOBILE,
           LTRIM(RTRIM(COALESCE(CANCELED,''))) AS CANCELED
    FROM dbo.APMAS WITH (NOLOCK)
"""


def _s(value: object) -> str:
    return " ".join(str(value or "").split())


def parse_branch(value: object) -> str:
    """``00000`` for head office, 5-digit branch number, or ``''`` when not stated."""
    raw = _s(value)
    if re.fullmatch(r"[0-9]{1,5}", raw):
        return raw.zfill(5)
    found = {m.group(1).zfill(5) if m.group(1) else "00000" for m in _MARK.finditer(raw)}
    return found.pop() if len(found) == 1 else ""


def branch_label(code: str) -> str:
    if not code:
        return ""
    return "สำนักงานใหญ่" if code == "00000" else f"สาขาที่ {code}"


def strip_branch(name: object) -> str:
    return _s(_MARK.sub(" ", _s(name)))


def same_name(a: object, b: object) -> bool:
    def key(v: object) -> str:
        v = strip_branch(v).replace("เเ", "แ")
        v = re.sub(r"ห้างหุ้นส่วนจำกัด|หจก\.?|บริษัท|บจก\.?|บมจ\.?|จำกัด|\(มหาชน\)", "", v)
        return re.sub(r"[\s.,()\"'-]", "", v).casefold()

    return bool(key(a)) and key(a) == key(b)


def _join(a: object, b: object) -> str:
    return " ".join(p for p in (_s(a), _s(b)) if p and p.upper() != "=DONE=")


def _split_address(addr: str) -> tuple[str, str] | None:
    if len(addr) <= ADDR_LEN:
        return addr, ""
    cut = addr.rfind(" ", 0, ADDR_LEN + 1)
    if cut <= 0 or len(addr) - cut - 1 > ADDR_LEN:
        return None
    return addr[:cut], addr[cut + 1 :]


def _identity(acctno: str, **kw: Any) -> dict[str, Any]:
    out = {
        "vendor_acctno": acctno,
        "legal_name": "",
        "tax_id": "",
        "address": "",
        "branch_code": "",
        "branch_label": "",
        "source": "",
        "issues": [],
        "acctname": "",
        "addr1": "",
        "addr2": "",
        **kw,
    }
    out["branch_label"] = branch_label(out["branch_code"])
    out["status"] = "review" if out["issues"] else "ok"
    return out


def resolve_tax_identity(
    acctno: str,
    apmas: Mapping[str, Any] | None,
    party: Mapping[str, Any] | None,
    *,
    invoice: Mapping[str, Any] | None = None,
    party_unavailable: bool = False,
) -> dict[str, Any]:
    """Combine APMAS and party_tax_info of one creditor. Conflicts leave the tax id blank."""
    acct = _s(acctno)
    a, p, inv = apmas or {}, party or {}, invoice or {}
    issues: list[str] = []
    a_raw, p_raw = _s(a.get("MOBILE")), _s(p.get("tax_payer_id"))
    a_id, p_id = normalize_tax_id(a_raw), normalize_tax_id(p_raw)
    a_name, p_name = _s(a.get("ACCTNAME")), _s(p.get("legal_name"))
    a_addr, p_addr = _join(a.get("ADDR1"), a.get("ADDR2")), _s(p.get("address"))

    tax_id, source = "", ""
    if party_unavailable:
        issues.append("registry_unavailable")
    elif a_id and p_id and a_id != p_id:
        issues.append("registry_tax_id_conflict")
    elif a_id:
        tax_id, source = a_id, "apmas+party" if p_id else "apmas"
    elif p_id:
        if a_name and p_name and not same_name(a_name, p_name):
            issues.append("registry_name_conflict")
        else:
            tax_id, source = p_id, "party"
    else:
        issues.append("tax_id_invalid" if (a_raw or p_raw) else "tax_id_missing")

    use_party = bool(tax_id) and tax_id == p_id
    name = (p_name if use_party and p_name else a_name) or ""
    a_branch = parse_branch(a_name) if a_name else ""
    p_branch = parse_branch(p_name) if use_party and p_name else ""
    branch = p_branch or a_branch
    if a_branch and p_branch and a_branch != p_branch:
        issues.append("registry_branch_conflict")
        branch = ""

    addr1, addr2 = _s(a.get("ADDR1")), _s(a.get("ADDR2"))
    if not a_addr:
        addr1 = addr2 = ""
    if use_party and p_addr and p_addr.replace(" ", "") != a_addr.replace(" ", ""):
        split = _split_address(p_addr)
        if split:
            addr1, addr2 = split
        elif not a_addr:
            issues.append("address_too_long")
    address = _join(addr1, addr2)

    inv_raw = _s(inv.get("vendor_tax_id"))
    inv_id = normalize_tax_id(inv_raw)
    if inv_raw and inv_id != tax_id:
        if inv_id and tax_id_checksum_ok(inv_id):
            if tax_id:
                issues.append("invoice_tax_id_conflict")
                tax_id = ""
        else:
            issues.append("invoice_tax_id_unreadable")
    inv_branch = parse_branch(inv.get("vendor_branch"))
    if inv_branch and branch and inv_branch != branch:
        issues.append("invoice_branch_conflict")

    if tax_id and not tax_id_checksum_ok(tax_id):
        issues.append("tax_id_checksum")
    if not name:
        issues.append("legal_name_missing")
    if not address and "address_too_long" not in issues:
        issues.append("address_missing")
    if not branch and "registry_branch_conflict" not in issues:
        issues.append("branch_missing")

    acctname = name
    if name and branch and parse_branch(name) != branch:
        acctname = f"{name} ({branch_label(branch)})"
    if len(acctname) > ACCTNAME_LEN:
        # APMAS holds the same entity's name within the column; otherwise flag it.
        if a_name and a_id == tax_id and tax_id and parse_branch(a_name) == branch:
            acctname = a_name
        else:
            issues.append("legal_name_too_long")
            acctname = ""

    return _identity(
        acct,
        legal_name=strip_branch(name),
        tax_id=tax_id,
        address=address,
        branch_code=branch,
        source=source if tax_id else "",
        issues=issues,
        acctname=acctname if tax_id else "",
        addr1=addr1 if tax_id else "",
        addr2=addr2 if tax_id else "",
    )


def snapshot_from_pimas(row: Mapping[str, Any]) -> dict[str, Any]:
    """Tax identity stored on a PIMAS row. Reads nothing from the registry."""
    name = _s(row.get("ACCTNAME"))
    tax_id = parse_tax_id_from_remarks(row.get("REMARKS"))
    address = _join(row.get("ADDR1"), row.get("ADDR2"))
    branch = parse_branch(name) if name else ""
    issues = [
        code
        for code, ok in (
            ("tax_id_missing", tax_id),
            ("legal_name_missing", name),
            ("address_missing", address),
            ("branch_missing", branch),
        )
        if not ok
    ]
    return _identity(
        _s(row.get("ACCTNO")),
        legal_name=strip_branch(name),
        tax_id=tax_id,
        address=address,
        branch_code=branch,
        source="pimas_snapshot",
        issues=issues,
        acctname=name,
        addr1=_s(row.get("ADDR1")),
        addr2=_s(row.get("ADDR2")),
    )


_ISSUE_TH = {
    "registry_unavailable": "อ่านทะเบียนเจ้าหนี้ไม่ได้",
    "registry_tax_id_conflict": "TAX ID ใน APMAS กับทะเบียนเจ้าหนี้ไม่ตรงกัน",
    "registry_name_conflict": "ชื่อเจ้าหนี้ใน APMAS กับทะเบียนเจ้าหนี้ไม่ตรงกัน",
    "registry_branch_conflict": "สาขาใน APMAS กับทะเบียนเจ้าหนี้ไม่ตรงกัน",
    "tax_id_invalid": "TAX ID ในทะเบียนไม่ใช่เลข 13 หลัก",
    "tax_id_missing": "ไม่มี TAX ID",
    "tax_id_checksum": "TAX ID ไม่ผ่านการตรวจหลักสุดท้าย",
    "tax_id_conflict": "TAX ID ในบิลไม่ตรงกับทะเบียนเจ้าหนี้ปัจจุบัน (คงเลขเดิมในบิล)",
    "invoice_tax_id_conflict": "TAX ID บนใบกำกับไม่ตรงกับทะเบียนเจ้าหนี้",
    "invoice_tax_id_unreadable": "อ่าน TAX ID บนใบกำกับไม่ชัด",
    "invoice_branch_conflict": "สาขาบนใบกำกับไม่ตรงกับทะเบียนเจ้าหนี้",
    "legal_name_missing": "ไม่มีชื่อตามกฎหมาย",
    "legal_name_too_long": "ชื่อตามกฎหมายยาวเกิน 60 ตัวอักษร",
    "address_missing": "ไม่มีที่อยู่",
    "address_too_long": "ที่อยู่ยาวเกินช่องในระบบเก่า",
    "branch_missing": "ไม่ระบุสำนักงานใหญ่/เลขสาขา",
}


def tax_warnings(identity: Mapping[str, Any] | None) -> list[str]:
    if not identity or not identity.get("issues"):
        return []
    what = ", ".join(_ISSUE_TH.get(i, i) for i in identity["issues"])
    return [f"ตรวจข้อมูลภาษีเจ้าหนี้ {identity.get('vendor_acctno') or ''}: {what}"]


def _row(res: Any) -> dict[str, Any] | None:
    row = res.mappings().first()
    if row is None or not hasattr(row, "keys"):
        return None
    return dict(row)


def party_tax_rows(acctno: str | None = None) -> dict[str, dict[str, Any]]:
    """``party_tax_info`` by exact supplier code. CUSTOMER rows can reuse APMAS codes."""
    from src.hq_receive.db import _rows, get_hq_receive_supabase_client

    client = get_hq_receive_supabase_client()
    out: dict[str, dict[str, Any]] = {}
    start = 0
    while True:
        q = (
            client.schema("public")
            .from_("party")
            .select("party_code,party_tax_info(legal_name,tax_payer_id,address,updated_at)")
            .in_("kind", ["SUPPLIER", "BOTH"])
            .eq("is_active", True)
        )
        if acctno is not None:
            q = q.eq("party_code", acctno)
        rows = _rows(q.order("party_code").range(start, start + 999).execute())
        for r in rows:
            info = r.get("party_tax_info") or []
            info = [info] if isinstance(info, dict) else info
            if len(info) > 1:
                raise ValueError(f"several tax records for {r.get('party_code')}")
            if info:
                out[_s(r.get("party_code")).upper()] = dict(info[0])
        if acctno is not None or len(rows) < 1000:
            return out
        start += 1000


def _invoice_tax(extraction_id: object) -> dict[str, Any]:
    if not extraction_id:
        return {}
    try:
        from src.hq_receive.invoice_ai import get_extraction

        return dict(get_extraction(str(extraction_id)).get("structured") or {})
    except Exception:
        logger.warning("invoice extraction %s unavailable", extraction_id, exc_info=True)
        return {}


def load_tax_identity(conn, acctno: str, *, extraction_id: object = None) -> dict[str, Any]:
    acct = _s(acctno)
    apmas = _row(
        conn.execute(
            text(APMAS_TAX_SQL + " WHERE LTRIM(RTRIM(ACCTNO)) = :tax_acct"), {"tax_acct": acct}
        )
    )
    unavailable = False
    party = None
    try:
        party = party_tax_rows(acct).get(acct.upper())
    except Exception:
        logger.warning("party tax lookup failed for %s", acct)
        unavailable = True
    return resolve_tax_identity(
        acct, apmas, party, invoice=_invoice_tax(extraction_id), party_unavailable=unavailable
    )


def child_tax_identity(conn, acctno: str, source_billno: str) -> dict[str, Any]:
    """CN/claim: keep the source bill's snapshot of the same creditor."""
    acct, src = _s(acctno), _s(source_billno)
    if src:
        row = _row(
            conn.execute(
                text(
                    """
                    SELECT TOP 1 LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
                           LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME,
                           LTRIM(RTRIM(COALESCE(ADDR1,''))) AS ADDR1,
                           LTRIM(RTRIM(COALESCE(ADDR2,''))) AS ADDR2,
                           LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS
                    FROM dbo.PIMAS
                    WHERE LTRIM(RTRIM(BILLNO)) = :tax_src
                      AND LTRIM(RTRIM(ACCTNO)) = :tax_acct
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = '1'
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
                    ORDER BY BILLDATE DESC
                    """
                ),
                {"tax_src": src, "tax_acct": acct},
            )
        )
        if row:
            snap = snapshot_from_pimas(row)
            if snap["tax_id"]:
                return snap
    return load_tax_identity(conn, acct)


def compare_snapshot(snap: dict[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
    """Flag differences with today's registry; the snapshot values stay as they are."""
    issues = list(snap["issues"])
    if snap["tax_id"] and current.get("tax_id") and snap["tax_id"] != current["tax_id"]:
        issues.append("tax_id_conflict")
    issues += [i for i in current.get("issues") or [] if i.startswith("registry_")]
    return _identity(snap["vendor_acctno"], **{**snap, "issues": issues})


def pimas_tax_columns(identity: Mapping[str, Any] | None, acctname: str) -> dict[str, Any]:
    """INSERT pieces for the snapshot; unchanged statement when there is none."""
    if not identity or not identity.get("tax_id"):
        return {"cols": "", "vals": "", "params": {}, "acctname": acctname}
    return {
        "cols": "ADDR1, ADDR2, ",
        "vals": ":addr1, :addr2, ",
        "params": {"addr1": identity["addr1"] or None, "addr2": identity["addr2"] or None},
        "acctname": clean_text(identity["acctname"], ACCTNAME_LEN) or acctname,
    }
