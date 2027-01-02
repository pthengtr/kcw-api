"""Make text safe for legacy PARTS9 (KSS) nvarchar columns.

SQL Server error 8152 ("String or binary data would be truncated") is raised when a
value is longer than the column. Python ``[:n]`` counts code points, but nvarchar
counts UTF-16 units, so fancy LINE display names (math script / emoji) overflow.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

from src.db.nvarchar import truncate_sql_nvarchar, truncate_sql_nvarchar_right

# Columns on dbo.PIMAS written by goods receive.
SALE_LEN = 15
RE_LEN = 10
ACCTNAME_LEN = 60
# Actual dbo.PIMAS.NOTENO nvarchar width (used to match already-stored values).
NOTENO_COL_LEN = 15
# Product / Kacc9-facing vendor bill limit — keep trailing digits (significant).
# DB allows 15; Kacc9 entry behaves as 13 (e.g. ID-O-261200113 → D-O-261200113).
VENDOR_BILLNO_LEN = 13
NOTENO_LEN = VENDOR_BILLNO_LEN  # alias for vendor-bill writes
PO_LEN = 15
# dbo.ICLOW.RCVDNO is nvarchar(12); native Kacc9 stores left-12 of BILLNO.
RCVDNO_LEN = 12
# dbo.PIMAS.REMARKS nvarchar(60) → 30 UTF-16 chars.
REMARKS_LEN = 30

# Overlay KCW purchase id stamped at the start of PIMAS.REMARKS (KBN… or legacy BN…).
_KCW_BILLNO_RE = re.compile(r"^(KBN|BN)(\d{9})$", re.IGNORECASE)
_KCW_IN_REMARKS_RE = re.compile(r"^(KBN|BN)(\d{9})\b", re.IGNORECASE)
# Return/claim internal docnos: KCCN6912-001 / 7KCWN6912-003 / KCDN6912-010 …
# Legacy PARTS9 also used KWCN… for warranty claims (same shape as KCWN).
_RETURN_CLAIM_DOC_RE = re.compile(
    r"^((?:7)?(?:KC(?:CN|WN|DN)|KWCN)\d{4}-\d{3})$",
    re.IGNORECASE,
)
_RETURN_CLAIM_IN_REMARKS_RE = re.compile(
    r"^((?:7)?(?:KC(?:CN|WN|DN)|KWCN)\d{4}-\d{3})\b",
    re.IGNORECASE,
)


def rcvdno_for_billno(billno: object) -> str:
    """PARTS9 ICLOW.RCVDNO value for a purchase ``BILLNO`` (left-12)."""
    return clean_text(billno, RCVDNO_LEN)

_CTRL = re.compile(r"[\x00-\x1f\x7f]+")
# OCR-only: strip edge junk that is not a letter/digit or a common bill mark.
# Keep ``-`` ``/`` ``#`` ``.`` ``&`` — real invoices use them (e.g. ``-202612/01807``).
_OCR_INVOICE_EDGE_JUNK = re.compile(r"^[^-A-Za-z0-9/#.&]+|[^-A-Za-z0-9/#.&]+$")


def _strip_combining_marks(value: str) -> str:
    """Drop Mn marks (e.g. Thai sara i) that are never part of a bill number."""
    return "".join(c for c in value if unicodedata.category(c) != "Mn")


def normalize_kcw_billno(value: object) -> str | None:
    """Return ``KBN…`` / ``BN…`` + 9 digits, or None if not a KCW overlay id."""
    raw = str(value or "").strip()
    m = _KCW_BILLNO_RE.match(raw)
    if not m:
        return None
    return f"{m.group(1).upper()}{m.group(2)}"


def normalize_return_claim_docno(value: object) -> str | None:
    """Return ``KCCN…`` / ``KCWN…`` / ``KCDN…`` / legacy ``KWCN…`` (optional ``7``), or None."""
    raw = str(value or "").strip()
    m = _RETURN_CLAIM_DOC_RE.match(raw)
    if not m:
        return None
    return m.group(1).upper()


def normalize_internal_docno(value: object) -> str | None:
    """Purchase KBN/BN or return/claim KCCN/KCWN/KCDN internal id."""
    return normalize_kcw_billno(value) or normalize_return_claim_docno(value)


def parse_kbn_from_remarks(remarks: object) -> str | None:
    """Leading purchase KCW id in ``PIMAS.REMARKS``, if present."""
    raw = str(remarks or "").strip()
    m = _KCW_IN_REMARKS_RE.match(raw)
    if not m:
        return None
    return f"{m.group(1).upper()}{m.group(2)}"


def parse_internal_docno_from_remarks(remarks: object) -> str | None:
    """Leading internal id in ``PIMAS.REMARKS`` (KBN/BN or KCCN/KCWN/KCDN)."""
    raw = str(remarks or "").strip()
    kbn = parse_kbn_from_remarks(raw)
    if kbn:
        return kbn
    m = _RETURN_CLAIM_IN_REMARKS_RE.match(raw)
    if not m:
        return None
    return m.group(1).upper()


def remarks_date_str(value: object = None, *, fallback: date | datetime | None = None) -> str:
    """``dd/mm/yy`` with Buddhist year (matches KBN YYMM convention)."""
    d: date | None = None
    if isinstance(value, datetime):
        d = value.date()
    elif isinstance(value, date):
        d = value
    else:
        raw = str(value or "").strip()
        if raw:
            for fmt, piece in (
                ("%Y-%m-%d", raw[:10]),
                ("%d/%m/%Y", raw[:10]),
                ("%d/%m/%y", raw[:8]),
            ):
                try:
                    d = datetime.strptime(piece, fmt).date()
                    break
                except ValueError:
                    continue
    if d is None:
        fb = fallback or datetime.now()
        d = fb.date() if isinstance(fb, datetime) else fb
    yy = (d.year + 543) % 100
    return f"{d.day:02d}/{d.month:02d}/{yy:02d}"


def normalize_tax_id(value: object) -> str:
    """13-digit taxpayer id as text (leading zero kept), or ``''``."""
    raw = re.sub(r"[\s-]", "", str(value or ""))
    if not re.fullmatch(r"[0-9]{13}", raw) or raw.startswith("000000000000"):
        return ""
    return raw


def tax_id_checksum_ok(tax_id: str) -> bool:
    total = sum(int(d) * (13 - i) for i, d in enumerate(tax_id[:12]))
    return len(tax_id) == 13 and (11 - total % 11) % 10 == int(tax_id[12])


def parse_tax_id_from_remarks(remarks: object) -> str:
    """Tax id PARTS9 keeps after ``##`` in ``PIMAS.REMARKS`` (same tail the VAT report reads)."""
    raw = str(remarks or "")
    if "#" not in raw:
        return ""
    return normalize_tax_id(raw.rsplit("#", 1)[-1])


def remarks_has_tax_data(remarks: object) -> bool:
    raw = str(remarks or "")
    return "#" in raw or len(re.sub(r"[^0-9]", "", raw)) == 13 and not parse_internal_docno_from_remarks(raw)


def remarks_with_tax_id(prefix: str, tax_id: str) -> str:
    """``<prefix>##<tax id>``. Never truncates: both parts must fit whole."""
    out = f"{prefix}##{tax_id}"
    if len(out.encode("utf-16-le")) // 2 > REMARKS_LEN:
        raise ValueError(f"REMARKS too long for tax id: {prefix!r}")
    return out


def format_pimas_remarks(
    kcw_billno: object,
    receive_date: object = None,
    *,
    tax_id: object = "",
    current: object = "",
) -> str:
    """``KBN691200001 12/12/69`` or ``KCCN6912-001 12/12/69`` for ``PIMAS.REMARKS``.

    With a tax id: ``KBN691200001##0105528034221``. Id, date and tax id do not fit
    together, so the date is left to ``PIMAS.BILLDATE``. A tax id already in
    ``current`` wins over ``tax_id``; tax data that cannot be carried over whole
    leaves ``current`` untouched.

    Max 30 UTF-16 chars. Used for purchase KBN and return/claim KCCN/KCWN/KCDN
    so PARTS9 keeps the internal id after ``BILLNO`` is later replaced by the
    vendor document number. ``NOTENO`` stays free for pay-notes.
    """
    kcw = normalize_internal_docno(kcw_billno) or str(kcw_billno or "").strip().upper()
    old = str(current or "").strip()
    if remarks_has_tax_data(old):
        kept = parse_tax_id_from_remarks(old)
        if not kept:
            return old
        head = kcw or remarks_date_str(receive_date)
        if len(f"{head}##{kept}".encode("utf-16-le")) // 2 > REMARKS_LEN:
            return old
        return remarks_with_tax_id(head, kept)
    tid = normalize_tax_id(tax_id)
    if tid:
        head = kcw or remarks_date_str(receive_date)
        if len(f"{head}##{tid}".encode("utf-16-le")) // 2 <= REMARKS_LEN:
            return remarks_with_tax_id(head, tid)
    if not kcw:
        return clean_text(remarks_date_str(receive_date), REMARKS_LEN)
    return clean_text(f"{kcw} {remarks_date_str(receive_date)}", REMARKS_LEN)


def classify_remarks_stamp(*, kcw_billno: object, current_remarks: object) -> str:
    """Backfill / adopt action for a PARTS9 remarks row.

    Returns ``plan``, ``skip_same``, or ``conflict``.
    """
    want = normalize_internal_docno(kcw_billno)
    if not want:
        return "conflict"
    have = parse_internal_docno_from_remarks(current_remarks)
    if have is None:
        raw = str(current_remarks or "").strip()
        if remarks_has_tax_data(raw) and not parse_tax_id_from_remarks(raw):
            return "conflict"
        return "plan"
    if have == want:
        return "skip_same"
    return "conflict"


def seq_from_prefixed_docno(docno: object, prefix: str) -> int | None:
    """Trailing integer sequence after ``prefix`` (e.g. ``KCCN6912-`` → ``001``)."""
    raw = str(docno or "").strip()
    pfx = str(prefix or "")
    if not raw or not pfx:
        return None
    if not raw.upper().startswith(pfx.upper()):
        return None
    tail = raw[len(pfx) :]
    if tail.isdigit():
        return int(tail)
    return None


def clean_text(value: object, max_len: int) -> str:
    """Strip control chars, collapse spaces, then truncate to ``max_len`` UTF-16 units."""
    raw = unicodedata.normalize("NFC", str(value or ""))
    raw = " ".join(_CTRL.sub(" ", raw).split())
    return truncate_sql_nvarchar(raw, max_len)


def clean_vendor_billno(value: object) -> str:
    """Normalize staff-entered vendor invoice for PARTS9 ``BILLNO`` / overlay (max 13).

    Keeps the trailing side when truncating (``ID-O-261200113`` → ``D-O-261200113``).
    Preserves leading/trailing bill marks such as ``-`` / ``/`` that staff typed.
    OCR edge-junk stripping belongs in ``clean_ocr_vendor_billno`` only.

    New HQ-receive posts use this value as ``PIMAS.BILLNO``. Do not use it to
    re-derive an already-stored legacy ``PIMAS.NOTENO`` for matching — use
    ``clean_text(..., NOTENO_COL_LEN)`` so pre-change left-fitted values still match.
    """
    raw = unicodedata.normalize("NFC", str(value or ""))
    raw = " ".join(_CTRL.sub(" ", raw).split())
    raw = _strip_combining_marks(raw)
    return truncate_sql_nvarchar_right(raw, VENDOR_BILLNO_LEN)


def is_legacy_bn_billno(billno: object) -> bool:
    """True when PARTS9 ``BILLNO`` is the old internal ``BN*`` id.

    On those rows the supplier invoice lived in ``NOTENO``. New-shape rows use
    the truncated invoice as ``BILLNO`` and leave ``NOTENO`` for pay-notes
    (ใบวางบิล), which may be shared across many bills.
    """
    return str(billno or "").strip().upper().startswith("BN")


def resolve_legacy_vendor_billno(*, billno: object, noteno: object = None) -> str:
    """Supplier invoice for legacy adopt / search — never a shared pay-note label.

    - New-shape: ``BILLNO`` is the invoice; ``NOTENO`` is ใบวางบิล (ignore for identity).
    - Legacy ``BN*``: invoice is still in ``NOTENO``; fall back to ``BILLNO`` if empty.
    """
    raw_bn = str(billno or "").strip()
    note = clean_vendor_billno(noteno)
    if is_legacy_bn_billno(raw_bn) and note:
        return note
    return clean_vendor_billno(raw_bn) or note or raw_bn


def _same_bill_token(left: object, right: object) -> bool:
    return str(left or "").strip().casefold() == str(right or "").strip().casefold()


def plan_imported_pay_note_vendor_fix(
    *,
    overlay_vendor_billno: object,
    overlay_doc_no: object = None,
    pimas_billno: object,
    pimas_noteno: object = None,
) -> dict[str, str] | None:
    """Correct an imported overlay bill that stored ใบวางบิล ``NOTENO`` as the vendor invoice.

    New-shape PARTS9 rows keep the supplier invoice in ``BILLNO`` and the pay-note
    label in ``NOTENO``. Older adopt copies used ``NOTENO`` whenever it was filled.
    Returns the overlay patch, or None when the row is already correct, is a legacy
    ``BN*`` invoice-in-NOTENO bill, or does not match that import bug.
    """
    billno = str(pimas_billno or "").strip()
    noteno = str(pimas_noteno or "").strip()
    vendor = str(overlay_vendor_billno or "").strip()
    if not billno or not vendor or not noteno:
        return None
    if is_legacy_bn_billno(billno):
        return None
    expected = resolve_legacy_vendor_billno(billno=billno, noteno=noteno)
    if not expected or _same_bill_token(vendor, expected):
        return None
    if not _same_bill_token(vendor, noteno) and not _same_bill_token(
        vendor, clean_vendor_billno(noteno)
    ):
        return None
    doc = str(overlay_doc_no or "").strip()
    patch = {"vendor_billno": expected, "old_vendor_billno": vendor}
    if not doc or _same_bill_token(doc, vendor):
        patch["doc_no"] = expected
    return patch


def clean_ocr_vendor_billno(value: object) -> str:
    """OCR / invoice-AI path: staff cleaner plus strip non-bill junk at the edges.

    Example: ``ิBV6912000006`` → ``BV6912000006``, ``***-202612/01807***`` →
    ``-202612/01807``. Does not strip hyphens or other common bill marks.
    """
    raw = unicodedata.normalize("NFC", str(value or ""))
    raw = " ".join(_CTRL.sub(" ", raw).split())
    raw = _OCR_INVOICE_EDGE_JUNK.sub("", raw)
    return clean_vendor_billno(raw)


def _is_legacy_safe_char(ch: str) -> bool:
    o = ord(ch)
    return (0x20 <= o < 0x7F) or (0x0E01 <= o <= 0x0E5B)  # ASCII or Thai


def legacy_staff_name(operator: object, max_len: int) -> str:
    """Name for PIMAS.SALE / PIMAS.RE that the old system can store.

    Plain Thai/ASCII names are kept. Names with special characters (emoji, math
    script, symbols) resolve to the staff nickname from the roster, otherwise the
    safe characters only, otherwise ``HQ``.
    """
    name = " ".join(str(operator or "").split())
    if name and all(_is_legacy_safe_char(c) for c in name):
        return truncate_sql_nvarchar(name, max_len)
    try:
        from src.online_sale.staff import match_staff

        hit = match_staff(name)
    except Exception:  # noqa: BLE001 - roster is a convenience only
        hit = None
    if hit:
        for cand in (hit.get("nick"), hit.get("full_name")):
            cand = " ".join(str(cand or "").split())
            if cand and len(cand) <= max_len and all(_is_legacy_safe_char(c) for c in cand):
                return cand
    # NFKD turns math-script letters into plain ASCII where possible.
    folded = unicodedata.normalize("NFKD", name)
    safe = " ".join("".join(c for c in folded if _is_legacy_safe_char(c)).split())
    return truncate_sql_nvarchar(safe, max_len) or "HQ"
