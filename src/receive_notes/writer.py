from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.receive_notes.config import ReceiveNotesSettings
from src.receive_notes.noteno import buddhist_yymm, next_noteno
from src.stock_check.parts9 import get_parts9_engine

_BKK = ZoneInfo("Asia/Bangkok")

# Marketplace / TAD debtor codes → RVI receipt series (online settlement).
RVI_ACCTNOS = frozenset(
    {
        "7LAZ1",
        "7LAZ2",
        "7LPNT",
        "7LICE",
        "7IAPL",
        "7SP",
        "7SPNT",
        "7SICE",
        "7IAPS",
        "7ICE",
    }
)


class ReceiveNoteWriteError(RuntimeError):
    def __init__(self, message: str, *, code: str = "write_failed"):
        super().__init__(message)
        self.code = code


def uses_rvi_voucher(acctno: str | None) -> bool:
    return (acctno or "").strip().upper() in RVI_ACCTNOS


def _writer_engine(settings: ReceiveNotesSettings) -> Engine:
    if not settings.pos_mssql_writer_username:
        raise ReceiveNoteWriteError(
            "POS_MSSQL_WRITER_USERNAME not configured",
            code="writer_not_configured",
        )
    return get_parts9_engine(writer=True)


def _map_write_exc(exc: Exception) -> ReceiveNoteWriteError:
    msg = str(exc).lower()
    if "permission" in msg or "denied" in msg:
        return ReceiveNoteWriteError(
            "KSS writer missing grants on RVMAS/SIMAS/BRDET "
            "(see scripts/sql/grant_receive_notes_writer.sql)",
            code="permission_denied",
        )
    return ReceiveNoteWriteError(str(exc), code="write_failed")


def voucher_stem(
    jourmode: str,
    when: datetime | None = None,
    *,
    acctno: str | None = None,
    refund: bool = False,
) -> str:
    """VAT → RC… ; Non-VAT → RCN… ; marketplace TAD → RVI… ; customer refund → PVN…"""
    yymm = buddhist_yymm(when)
    if refund:
        # Customer credit refund (ใบสำคัญจ่าย) — Service AR only; not PVMAS AP.
        return f"PVN{yymm}-"
    if uses_rvi_voucher(acctno):
        return f"RVI{yymm}-"
    mode = (jourmode or "1").strip() or "1"
    if mode == "2":
        return f"RCN{yymm}-"
    return f"RC{yymm}-"


def next_voucno(
    conn,
    *,
    jourmode: str,
    when: datetime | None = None,
    acctno: str | None = None,
    refund: bool = False,
) -> str:
    """Allocate next receipt VOUCNO for the note's JOURMODE.

    Uses MAX across RVMAS and BRDET so canceled receipts (VOUCNO cleared from
    RVMAS but kept on soft-canceled BRDET) are never reused.
    """
    stem = voucher_stem(jourmode, when, acctno=acctno, refund=refund)
    row = conn.execute(
        text(
            """
            SELECT MAX(v) AS max_no FROM (
              SELECT LTRIM(RTRIM(VOUCNO)) AS v FROM dbo.RVMAS WHERE VOUCNO LIKE :pat
              UNION ALL
              SELECT LTRIM(RTRIM(VOUCNO)) AS v FROM dbo.BRDET WHERE VOUCNO LIKE :pat
            ) x
            """
        ),
        {"pat": stem + "%"},
    ).mappings().first()
    max_no = (row or {}).get("max_no") or ""
    seq = 1
    if max_no and "-" in str(max_no):
        try:
            seq = int(str(max_no).rsplit("-", 1)[-1]) + 1
        except ValueError:
            seq = 1
    candidate = f"{stem}{seq:03d}"
    if len(candidate) > 15:
        raise ReceiveNoteWriteError("generated VOUCNO exceeds 15 chars", code="voucno_overflow")
    return candidate


def proof_required(*, voucno: str = "", settle_method: str = "") -> bool:
    """RVI marketplace receipts, PVN cash refunds, and cash settles skip the proof tab.

    ``settle_method='multi'`` always needs proof unless the voucher is RVI (transfer /
    cheque portion of a split receive must still be attached).
    """
    method = (settle_method or "").strip().lower()
    vo = (voucno or "").strip().upper()
    if vo.startswith("RVI"):
        return False
    if method == "cash":
        return False
    # Customer refund PVN: transfer/cheque still need proof; cash already skipped.
    # Multi-channel receives include non-cash legs → proof required.
    return True


def _parse_day(raw: str | None, fallback: datetime) -> datetime:
    text_v = (raw or "").strip()
    if text_v:
        return datetime.strptime(text_v[:10], "%Y-%m-%d")
    return fallback


def create_receive_note(
    *,
    settings: ReceiveNotesSettings,
    acctno: str,
    acctname: str,
    billnos: list[str],
    operator: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Create ใบวางบิล (NR) — does not cut AR."""
    if not settings.receive_notes_write_enabled:
        raise ReceiveNoteWriteError("RECEIVE_NOTES_WRITE_ENABLED is false", code="write_disabled")

    from src.receive_notes.parts9 import bill_open_amount, fetch_bills_for_receive

    acct = (acctno or "").strip()
    name = (acctname or "").strip()
    if not acct:
        raise ReceiveNoteWriteError("acctno required", code="validation")

    site = settings.site
    write_eng = engine or _writer_engine(settings)
    try:
        bills = fetch_bills_for_receive(site, acct, billnos, engine=engine)
        if len(bills) != len({b.strip() for b in billnos if b.strip()}):
            raise ReceiveNoteWriteError("one or more bills unavailable for note", code="bill_invalid")

        jourmodes = {str(b.get("JOURMODE") or "1").strip() or "1" for b in bills}
        if len(jourmodes) > 1:
            raise ReceiveNoteWriteError(
                "mixed VAT/non-VAT bills — split note per JOURMODE",
                code="mixed_jourmode",
            )
        jourmode = jourmodes.pop()
        billamt = round(sum(bill_open_amount(b) for b in bills), 2)
        billcnt = len(bills)
        notedate = datetime.now(_BKK).replace(hour=0, minute=0, second=0, microsecond=0)

        with write_eng.begin() as conn:
            noteno = next_noteno(conn, jourmode=jourmode, when=notedate)
            conn.execute(
                text(
                    """
                    INSERT INTO dbo.RVMAS (
                      JOURMODE, JOURTYPE, NOTED, NOTEDATE, NOTENO,
                      ACCTNO, ACCTNAME, BILLCNT, BILLAMT,
                      DEPTNO, BOOKNO, VOUCED,
                      POSTED1, POSTED2, DONE, CANCELED
                    )
                    VALUES (
                      :jourmode, 'NR', 'Y', :notedate, :noteno,
                      :acctno, :acctname, :billcnt, :billamt,
                      '1', '1', 'N',
                      'N', 'N', 'N', 'N'
                    )
                    """
                ),
                {
                    "jourmode": jourmode,
                    "notedate": notedate,
                    "noteno": noteno,
                    "acctno": acct,
                    "acctname": name[:60],
                    "billcnt": billcnt,
                    "billamt": billamt,
                },
            )
            stamped = 0
            for bill in bills:
                bno = str(bill.get("BILLNO") or "").strip()
                # Require empty NOTENO so a concurrent create cannot steal stamps
                # from another note (double-submit race).
                result = conn.execute(
                    text(
                        """
                        UPDATE dbo.SIMAS
                        SET NOTENO = :noteno, NOTEDATE = :notedate
                        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                          AND LTRIM(RTRIM(BILLNO)) = :billno
                          AND ISNULL(LTRIM(RTRIM(VOUCNO2)), '') = ''
                          AND ISNULL(PAID, 'N') = 'N'
                          AND ISNULL(CANCELED, 'N') <> 'Y'
                          AND ISNULL(LTRIM(RTRIM(NOTENO)), '') = ''
                        """
                    ),
                    {
                        "noteno": noteno,
                        "notedate": notedate,
                        "acctno": acct,
                        "billno": bno,
                    },
                )
                if int(result.rowcount or 0) != 1:
                    raise ReceiveNoteWriteError(
                        f"bill already on another note or unavailable: {bno}",
                        code="bill_conflict",
                    )
                stamped += 1
            if stamped != billcnt:
                raise ReceiveNoteWriteError(
                    "SIMAS stamp count mismatch",
                    code="stamp_mismatch",
                )
    except ReceiveNoteWriteError:
        raise
    except Exception as exc:
        raise _map_write_exc(exc) from exc

    _ = operator
    return {
        "acctno": acct,
        "noteno": noteno,
        "billcnt": billcnt,
        "billamt": billamt,
        "notedate": notedate.date().isoformat(),
        "jourmode": jourmode,
    }


def update_receive_note(
    *,
    settings: ReceiveNotesSettings,
    acctno: str,
    noteno: str,
    billnos: list[str],
    operator: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Update bill membership on an unvouchered receive note."""
    if not settings.receive_notes_write_enabled:
        raise ReceiveNoteWriteError("RECEIVE_NOTES_WRITE_ENABLED is false", code="write_disabled")

    from src.receive_notes.parts9 import fetch_bills_for_receive, list_note_bills

    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        raise ReceiveNoteWriteError("acctno and noteno required", code="validation")

    requested = [b.strip() for b in billnos if (b or "").strip()]
    if not requested:
        raise ReceiveNoteWriteError("select at least one bill", code="validation")
    if len(requested) != len(set(requested)):
        raise ReceiveNoteWriteError("duplicate bill numbers", code="validation")

    site = settings.site
    write_eng = engine or _writer_engine(settings)
    billcnt = 0
    billamt = 0.0
    try:
        with write_eng.begin() as conn:
            header = conn.execute(
                text(
                    """
                    SELECT TOP 1 ID, JOURMODE, VOUCED, VOUCNO, NOTEDATE
                    FROM dbo.RVMAS
                    WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                      AND LTRIM(RTRIM(NOTENO)) = :noteno
                      AND NOTED = 'Y'
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"acctno": acct, "noteno": note},
            ).mappings().first()
            if not header:
                raise ReceiveNoteWriteError("note not found in KSS", code="not_found")
            if str(header.get("VOUCED") or "N").strip().upper() == "Y" or (header.get("VOUCNO") or "").strip():
                raise ReceiveNoteWriteError("note already vouchered", code="not_editable")

            current_rows = list_note_bills(site, acct, note, engine=write_eng)
            current_nos = {str(b.get("BILLNO") or "").strip() for b in current_rows}
            requested_set = set(requested)
            to_remove = current_nos - requested_set
            to_add = requested_set - current_nos

            if to_add:
                new_bills = fetch_bills_for_receive(
                    site, acct, sorted(to_add), engine=write_eng, noteno=note
                )
                if len(new_bills) != len(to_add):
                    raise ReceiveNoteWriteError("one or more bills unavailable for note", code="bill_invalid")
            else:
                new_bills = []

            all_bills = fetch_bills_for_receive(
                site, acct, requested, engine=write_eng, noteno=note
            )
            if len(all_bills) != len(requested):
                raise ReceiveNoteWriteError("one or more bills unavailable for note", code="bill_invalid")

            jourmodes = {str(b.get("JOURMODE") or "1").strip() or "1" for b in all_bills}
            if len(jourmodes) > 1:
                raise ReceiveNoteWriteError(
                    "mixed VAT/non-VAT bills — split note per JOURMODE",
                    code="mixed_jourmode",
                )

            notedate = header.get("NOTEDATE")
            if isinstance(notedate, datetime):
                pass
            elif notedate:
                notedate = datetime.strptime(str(notedate)[:10], "%Y-%m-%d")
            else:
                notedate = datetime.now(_BKK).replace(hour=0, minute=0, second=0, microsecond=0)

            for bno in to_remove:
                conn.execute(
                    text(
                        """
                        UPDATE dbo.SIMAS
                        SET NOTENO = '', NOTEDATE = NULL
                        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                          AND LTRIM(RTRIM(BILLNO)) = :billno
                          AND LTRIM(RTRIM(NOTENO)) = :noteno
                          AND ISNULL(LTRIM(RTRIM(VOUCNO2)), '') = ''
                          AND ISNULL(PAID, 'N') = 'N'
                        """
                    ),
                    {"acctno": acct, "billno": bno, "noteno": note},
                )

            for bill in new_bills:
                bno = str(bill.get("BILLNO") or "").strip()
                conn.execute(
                    text(
                        """
                        UPDATE dbo.SIMAS
                        SET NOTENO = :noteno, NOTEDATE = :notedate
                        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                          AND LTRIM(RTRIM(BILLNO)) = :billno
                          AND ISNULL(LTRIM(RTRIM(VOUCNO2)), '') = ''
                          AND ISNULL(PAID, 'N') = 'N'
                          AND (
                            ISNULL(LTRIM(RTRIM(NOTENO)), '') = ''
                            OR LTRIM(RTRIM(NOTENO)) = :noteno
                          )
                        """
                    ),
                    {
                        "noteno": note,
                        "notedate": notedate,
                        "acctno": acct,
                        "billno": bno,
                    },
                )

            from src.receive_notes.parts9 import bill_open_amount as _open_amt

            billamt = sum(_open_amt(b) for b in all_bills)
            billcnt = len(all_bills)
            conn.execute(
                text(
                    """
                    UPDATE dbo.RVMAS
                    SET BILLCNT = :billcnt, BILLAMT = :billamt
                    WHERE ID = :id
                      AND ISNULL(VOUCED, 'N') <> 'Y'
                    """
                ),
                {"billcnt": billcnt, "billamt": billamt, "id": header["ID"]},
            )
    except ReceiveNoteWriteError:
        raise
    except Exception as exc:
        raise _map_write_exc(exc) from exc

    _ = operator
    return {
        "acctno": acct,
        "noteno": note,
        "billcnt": billcnt,
        "billamt": billamt,
    }


def cancel_unvouchered_receive_note(
    *,
    settings: ReceiveNotesSettings,
    acctno: str,
    noteno: str,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Soft-cancel an unvouchered receive note in KSS (no hard DELETE)."""
    if not settings.receive_notes_write_enabled:
        raise ReceiveNoteWriteError("RECEIVE_NOTES_WRITE_ENABLED is false", code="write_disabled")

    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        raise ReceiveNoteWriteError("acctno and noteno required", code="validation")

    write_eng = engine or _writer_engine(settings)
    try:
        with write_eng.begin() as conn:
            header = conn.execute(
                text(
                    """
                    SELECT TOP 1 ID, VOUCED, CANCELED
                    FROM dbo.RVMAS
                    WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                      AND LTRIM(RTRIM(NOTENO)) = :noteno
                    """
                ),
                {"acctno": acct, "noteno": note},
            ).mappings().first()
            if not header:
                return {"acctno": acct, "noteno": note, "canceled": False, "reason": "not_found"}
            if str(header.get("VOUCED") or "N").strip().upper() == "Y":
                raise ReceiveNoteWriteError(
                    "cannot cancel vouchered note",
                    code="already_vouchered",
                )
            if str(header.get("CANCELED") or "N").strip().upper() == "Y":
                return {"acctno": acct, "noteno": note, "canceled": False, "reason": "already_canceled"}

            conn.execute(
                text(
                    """
                    UPDATE dbo.SIMAS
                    SET NOTENO = '', NOTEDATE = NULL
                    WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                      AND LTRIM(RTRIM(NOTENO)) = :noteno
                      AND ISNULL(LTRIM(RTRIM(VOUCNO2)), '') = ''
                    """
                ),
                {"acctno": acct, "noteno": note},
            )
            conn.execute(
                text(
                    """
                    UPDATE dbo.RVMAS
                    SET CANCELED = 'Y'
                    WHERE ID = :id
                      AND ISNULL(VOUCED, 'N') <> 'Y'
                    """
                ),
                {"id": header["ID"]},
            )
    except ReceiveNoteWriteError:
        raise
    except Exception as exc:
        raise _map_write_exc(exc) from exc

    return {"acctno": acct, "noteno": note, "canceled": True}


def cancel_receipt_voucher(
    *,
    settings: ReceiveNotesSettings,
    acctno: str,
    noteno: str,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Undo a receipt voucher: soft-cancel BRDET, clear payment stamps, restore note.

    Keeps the billing note (`RVMAS` + `SIMAS.NOTENO`) so it returns to รอรับชำระ
    and can be settled again. Canceled BRDET rows remain for KSS history
    (CANCELED='Y') and to prevent VOUCNO reuse.
    """
    if not settings.receive_notes_write_enabled:
        raise ReceiveNoteWriteError("RECEIVE_NOTES_WRITE_ENABLED is false", code="write_disabled")

    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        raise ReceiveNoteWriteError("acctno and noteno required", code="validation")

    write_eng = engine or _writer_engine(settings)
    try:
        with write_eng.begin() as conn:
            header = conn.execute(
                text(
                    """
                    SELECT TOP 1
                      ID, VOUCED, VOUCNO, VOUCDATE, JOURTYPE, DISCOUNT, NETAMT,
                      PAYAMT, CHKAMT, CASHAMT, PAID, DONE, POSTED1, POSTED2, BILLAMT
                    FROM dbo.RVMAS
                    WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                      AND LTRIM(RTRIM(NOTENO)) = :noteno
                      AND NOTED = 'Y'
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"acctno": acct, "noteno": note},
            ).mappings().first()
            if not header:
                raise ReceiveNoteWriteError("note not found in KSS", code="not_found")

            voucno = str(header.get("VOUCNO") or "").strip()
            vouced = str(header.get("VOUCED") or "N").strip().upper() == "Y"
            if not vouced or not voucno:
                raise ReceiveNoteWriteError(
                    "note is not vouchered — nothing to cancel",
                    code="not_vouchered",
                )
            if str(header.get("DONE") or "N").strip().upper() == "Y":
                raise ReceiveNoteWriteError(
                    "cannot cancel posted/done voucher",
                    code="already_done",
                )
            if str(header.get("POSTED1") or "N").strip().upper() == "Y" or str(
                header.get("POSTED2") or "N"
            ).strip().upper() == "Y":
                raise ReceiveNoteWriteError(
                    "cannot cancel posted voucher",
                    code="already_posted",
                )

            brdet = conn.execute(
                text(
                    """
                    UPDATE dbo.BRDET
                    SET CANCELED = 'Y'
                    WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"voucno": voucno},
            )
            brdet_canceled = int(brdet.rowcount or 0)

            conn.execute(
                text(
                    """
                    UPDATE dbo.SIMAS
                    SET VOUCNO2 = '',
                        VOUCDATE2 = NULL,
                        PAID = 'N',
                        PAYSTAT = ''
                    WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                      AND LTRIM(RTRIM(NOTENO)) = :noteno
                      AND LTRIM(RTRIM(COALESCE(VOUCNO2, ''))) = :voucno
                    """
                ),
                {"acctno": acct, "noteno": note, "voucno": voucno},
            )

            conn.execute(
                text(
                    """
                    UPDATE dbo.RVMAS
                    SET VOUCED = 'N',
                        VOUCDATE = NULL,
                        VOUCNO = '',
                        RCPTNO = '',
                        JOURTYPE = 'NR',
                        DISCOUNT = NULL,
                        NETAMT = NULL,
                        PAYAMT = NULL,
                        CHKAMT = NULL,
                        CASHAMT = NULL,
                        PAID = 'N'
                    WHERE ID = :id
                      AND VOUCED = 'Y'
                      AND LTRIM(RTRIM(COALESCE(VOUCNO, ''))) = :voucno
                    """
                ),
                {"id": header["ID"], "voucno": voucno},
            )
    except ReceiveNoteWriteError:
        raise
    except Exception as exc:
        raise _map_write_exc(exc) from exc

    voucd = header.get("VOUCDATE")
    if isinstance(voucd, datetime):
        voucdate = voucd.date().isoformat()
    else:
        voucdate = str(voucd)[:10] if voucd else None

    return {
        "acctno": acct,
        "noteno": note,
        "voucno": voucno,
        "voucdate": voucdate,
        "billamt": float(header.get("BILLAMT") or 0),
        "discount": float(header.get("DISCOUNT") or 0),
        "netamt": float(header.get("NETAMT") or 0),
        "brdet_canceled": brdet_canceled,
        "canceled": True,
    }


def _stamp_simas_paid(conn, *, acctno: str, billno: str, voucno: str, voucd: datetime) -> None:
    conn.execute(
        text(
            """
            UPDATE dbo.SIMAS
            SET VOUCNO2 = :voucno,
                VOUCDATE2 = :voucd,
                PAID = 'Y',
                PAYSTAT = '$'
            WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
              AND LTRIM(RTRIM(BILLNO)) = :billno
              AND ISNULL(LTRIM(RTRIM(VOUCNO2)), '') = ''
              AND ISNULL(PAID, 'N') = 'N'
              AND ISNULL(CANCELED, 'N') <> 'Y'
            """
        ),
        {"voucno": voucno, "voucd": voucd, "acctno": acctno, "billno": billno},
    )


def existing_voucno_for_note_bills(
    site: str,
    acctno: str,
    noteno: str,
    billnos: list[str],
    *,
    engine: Engine | None = None,
) -> str | None:
    """Return VOUCNO2 when every requested note bill is already stamped with the same voucher.

    Used to detect PARTS9-native receives that cut SIMAS without updating the BN/BNN
    ``RVMAS`` note (orphan CR header). Returns None when bills are mixed/unpaid.
    """
    from src.receive_notes.parts9 import list_note_bills

    wanted = {b.strip() for b in billnos if (b or "").strip()}
    if not wanted:
        return None
    rows = list_note_bills(site, acctno, noteno, engine=engine)
    by_no = {str(r.get("BILLNO") or "").strip(): r for r in rows}
    if not wanted.issubset(by_no):
        return None
    stamps: set[str] = set()
    for bno in wanted:
        vo = str(by_no[bno].get("VOUCNO2") or "").strip()
        paid = str(by_no[bno].get("PAID") or "N").strip().upper()
        if not vo or paid != "Y":
            return None
        stamps.add(vo)
    if len(stamps) != 1:
        return None
    return next(iter(stamps))


def adopt_existing_receipt_onto_note(
    *,
    settings: ReceiveNotesSettings,
    acctno: str,
    noteno: str,
    voucno: str,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Link an existing PARTS9 CR onto our unvouchered BN/BNN note (no second AR cut).

    PARTS9-native receive creates a separate ``JOURTYPE='CR'`` row with empty ``NOTENO``
    while stamping ``SIMAS.VOUCNO2``. Our รอรับชำระ note stays ``VOUCED='N'``, so staff
    retries fail with ``bills unavailable``. This adopts the CR onto the note and
    soft-cancels the orphan CR header so ``VOUCNO`` stays unique on live RVMAS.
    """
    if not settings.receive_notes_write_enabled:
        raise ReceiveNoteWriteError("RECEIVE_NOTES_WRITE_ENABLED is false", code="write_disabled")

    from src.receive_notes.parts9 import list_note_bills

    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    vno = (voucno or "").strip()
    if not acct or not note or not vno:
        raise ReceiveNoteWriteError("acctno, noteno, and voucno required", code="validation")

    site = settings.site
    note_bills = list_note_bills(site, acct, note, engine=engine)
    if not note_bills:
        raise ReceiveNoteWriteError("no bills on note", code="validation")
    for bill in note_bills:
        stamped = str(bill.get("VOUCNO2") or "").strip()
        paid = str(bill.get("PAID") or "N").strip().upper()
        if stamped != vno or paid != "Y":
            raise ReceiveNoteWriteError(
                f"bill {bill.get('BILLNO')} is not stamped with {vno}",
                code="bill_invalid",
            )

    write_eng = engine or _writer_engine(settings)
    try:
        with write_eng.begin() as conn:
            header = conn.execute(
                text(
                    """
                    SELECT TOP 1 ID, JOURMODE, BILLAMT, VOUCED, VOUCNO, ACCTNAME
                    FROM dbo.RVMAS
                    WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                      AND LTRIM(RTRIM(NOTENO)) = :noteno
                      AND NOTED = 'Y'
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"acctno": acct, "noteno": note},
            ).mappings().first()
            if not header:
                raise ReceiveNoteWriteError("note not found in KSS", code="not_found")
            if str(header.get("VOUCED") or "N").strip().upper() == "Y" or (
                header.get("VOUCNO") or ""
            ).strip():
                existing_vo = str(header.get("VOUCNO") or "").strip()
                if existing_vo == vno:
                    return {
                        "acctno": acct,
                        "noteno": note,
                        "voucno": vno,
                        "voucdate": None,
                        "billamt": float(header.get("BILLAMT") or 0),
                        "discount": 0.0,
                        "netamt": float(header.get("BILLAMT") or 0),
                        "idempotent": True,
                        "adopted": True,
                        "stamped_bills": [
                            str(b.get("BILLNO") or "").strip() for b in note_bills
                        ],
                    }
                raise ReceiveNoteWriteError("note already vouchered", code="already_vouchered")

            orphan = conn.execute(
                text(
                    """
                    SELECT TOP 1
                      ID, JOURMODE, VOUCDATE, BILLAMT, DISCOUNT, NETAMT, PAYAMT,
                      CHKAMT, CASHAMT, BILLCNT, ACCTNAME
                    FROM dbo.RVMAS
                    WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
                      AND LTRIM(RTRIM(ACCTNO)) = :acctno
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                      AND ISNULL(LTRIM(RTRIM(NOTENO)), '') = ''
                    ORDER BY ID DESC
                    """
                ),
                {"voucno": vno, "acctno": acct},
            ).mappings().first()
            if not orphan:
                # Voucher may already be note-shaped under another path; refuse new cut.
                linked = conn.execute(
                    text(
                        """
                        SELECT TOP 1 ID, LTRIM(RTRIM(NOTENO)) AS noteno
                        FROM dbo.RVMAS
                        WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
                          AND ISNULL(CANCELED, 'N') <> 'Y'
                        """
                    ),
                    {"voucno": vno},
                ).mappings().first()
                if linked and str(linked.get("noteno") or "").strip():
                    raise ReceiveNoteWriteError(
                        f"voucher {vno} already linked to note {linked.get('noteno')}",
                        code="already_vouchered",
                    )
                raise ReceiveNoteWriteError(
                    f"existing voucher {vno} not found for adopt",
                    code="not_found",
                )

            brdet_ok = conn.execute(
                text(
                    """
                    SELECT TOP 1 ID FROM dbo.BRDET
                    WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"voucno": vno},
            ).first()
            if brdet_ok is None:
                raise ReceiveNoteWriteError(
                    f"voucher {vno} has no BRDET — refuse adopt",
                    code="bill_invalid",
                )

            billamt = float(orphan.get("BILLAMT") or header.get("BILLAMT") or 0)
            disc = orphan.get("DISCOUNT")
            disc_f = float(disc) if disc is not None else 0.0
            netamt = float(
                orphan.get("NETAMT")
                if orphan.get("NETAMT") is not None
                else (orphan.get("PAYAMT") if orphan.get("PAYAMT") is not None else billamt - disc_f)
            )
            cashamt = orphan.get("CASHAMT")
            voucd = orphan.get("VOUCDATE") or datetime.now(_BKK).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            billcnt = int(orphan.get("BILLCNT") or len(note_bills) or 1)
            jourmode = str(
                orphan.get("JOURMODE") or header.get("JOURMODE") or "1"
            ).strip() or "1"

            conn.execute(
                text(
                    """
                    UPDATE dbo.RVMAS
                    SET VOUCED = 'Y',
                        VOUCDATE = :voucd,
                        VOUCNO = :voucno,
                        RCPTNO = :voucno,
                        JOURTYPE = 'CR',
                        DISCOUNT = :discount,
                        NETAMT = :netamt,
                        PAYAMT = :netamt,
                        CHKAMT = :netamt,
                        CASHAMT = :cashamt,
                        PAID = 'Y',
                        BILLAMT = :billamt,
                        BILLCNT = :billcnt
                    WHERE ID = :id
                      AND ISNULL(VOUCED, 'N') <> 'Y'
                      AND ISNULL(LTRIM(RTRIM(VOUCNO)), '') = ''
                    """
                ),
                {
                    "voucd": voucd,
                    "voucno": vno,
                    "discount": disc if disc is not None else None,
                    "netamt": netamt,
                    "cashamt": cashamt,
                    "billamt": billamt,
                    "billcnt": billcnt,
                    "id": header["ID"],
                },
            )
            if conn.execute(
                text(
                    """
                    SELECT TOP 1 ID FROM dbo.RVMAS
                    WHERE ID = :id AND LTRIM(RTRIM(VOUCNO)) = :voucno
                    """
                ),
                {"id": header["ID"], "voucno": vno},
            ).first() is None:
                raise ReceiveNoteWriteError(
                    "note already vouchered (concurrent)",
                    code="already_vouchered",
                )

            # Soft-cancel orphan CR header so live VOUCNO stays on the note row only.
            conn.execute(
                text(
                    """
                    UPDATE dbo.RVMAS
                    SET CANCELED = 'Y'
                    WHERE ID = :id
                      AND LTRIM(RTRIM(VOUCNO)) = :voucno
                      AND ISNULL(LTRIM(RTRIM(NOTENO)), '') = ''
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"id": orphan["ID"], "voucno": vno},
            )
    except ReceiveNoteWriteError:
        raise
    except Exception as exc:
        raise _map_write_exc(exc) from exc

    if isinstance(voucd, datetime):
        voucdate = voucd.date().isoformat()
    else:
        voucdate = str(voucd)[:10] if voucd else None

    return {
        "acctno": acct,
        "acctname": str(
            orphan.get("ACCTNAME") or header.get("ACCTNAME") or ""
        ).strip(),
        "noteno": note,
        "voucno": vno,
        "voucdate": voucdate,
        "jourmode": jourmode,
        "billamt": billamt,
        "discount": disc_f,
        "netamt": netamt,
        "cash_amt": float(cashamt or 0),
        "brdet_count": 0,
        "allocations": [],
        "stamped_bills": [str(b.get("BILLNO") or "").strip() for b in note_bills],
        "idempotent": True,
        "adopted": True,
    }


def _insert_brdet_lines(
    conn,
    *,
    jourmode: str,
    voucno: str,
    voucd: datetime,
    brdet_lines: list[dict[str, Any]],
) -> None:
    for line in brdet_lines:
        chkamt = float(line.get("chkamt") or 0)
        if chkamt <= 0:
            raise ReceiveNoteWriteError("BRDET CHKAMT must be > 0", code="validation")
        chkno = str(line.get("chkno") or "").strip()
        bankname = str(line.get("bankname") or "").strip()[:60]
        bank_gl = str(line.get("acctno") or "").strip()[:10]
        paytype = int(line.get("paytype") or 2)
        chkdate = _parse_day(str(line.get("chkdate") or ""), voucd)
        conn.execute(
            text(
                """
                INSERT INTO dbo.BRDET (
                  JOURMODE, JOURTYPE, VOUCDATE, VOUCNO, ACCTNO, PAYTYPE,
                  CHKNO, CHKDATE, CHKAMT, BANKNAME, STATUS, CANCELED, DONE
                )
                VALUES (
                  :jourmode, 'CR', :voucd, :voucno, :bank_gl, :paytype,
                  :chkno, :chkdate, :chkamt, :bankname, '=', 'N', 'N'
                )
                """
            ),
            {
                "jourmode": jourmode,
                "voucd": voucd,
                "voucno": voucno,
                "bank_gl": bank_gl or None,
                "paytype": paytype,
                "chkno": (chkno[:15] if chkno else None),
                "chkdate": chkdate,
                "chkamt": chkamt,
                "bankname": bankname or None,
            },
        )


def create_receipt_voucher(
    *,
    settings: ReceiveNotesSettings,
    acctno: str,
    acctname: str,
    bill_allocations: list[dict[str, Any]],
    brdet_lines: list[dict[str, Any]],
    discount: float = 0.0,
    noteno: str | None = None,
    existing_voucno: str | None = None,
    operator: str | None = None,
    engine: Engine | None = None,
    refund: bool | None = None,
) -> dict[str, Any]:
    """Create or complete an AR receipt / refund voucher (CR). Idempotent if existing_voucno set.

    When ``refund`` is True (or net is negative), allocates ``PVN{YYMM}-`` and treats
    BRDET CHKAMT as the positive payout amount matching ``abs(netamt)``.
    """
    if not settings.receive_notes_write_enabled:
        raise ReceiveNoteWriteError("RECEIVE_NOTES_WRITE_ENABLED is false", code="write_disabled")

    from src.receive_notes.parts9 import fetch_bills_for_receive, get_voucher_header

    acct = (acctno or "").strip()
    name = (acctname or "").strip()
    note = (noteno or "").strip() or None
    if not acct:
        raise ReceiveNoteWriteError("acctno required", code="validation")
    if not note:
        raise ReceiveNoteWriteError(
            "noteno required — receive voucher must start from a ใบวางบิล",
            code="note_required",
        )
    if not bill_allocations:
        raise ReceiveNoteWriteError("select at least one bill", code="validation")

    site = settings.site
    # Idempotent resync: voucher already in KSS
    if existing_voucno:
        existing = get_voucher_header(site, existing_voucno, engine=engine)
        if existing:
            return {
                "acctno": acct,
                "noteno": note or existing.get("NOTENO"),
                "voucno": existing_voucno,
                "voucdate": existing.get("VOUCDATE"),
                "billamt": float(existing.get("BILLAMT") or 0),
                "discount": float(existing.get("DISCOUNT") or 0),
                "netamt": float(existing.get("NETAMT") or existing.get("PAYAMT") or 0),
                "idempotent": True,
                "stamped_bills": [],
            }

    billnos = [str(a.get("billno") or "").strip() for a in bill_allocations]
    bills = fetch_bills_for_receive(site, acct, billnos, engine=engine, noteno=note)
    by_no = {str(b.get("BILLNO") or "").strip(): b for b in bills}
    if len(by_no) != len(set(billnos)):
        missing = [b for b in billnos if b not in by_no]
        # PARTS9-native CR may have stamped SIMAS without updating our BN/BNN note.
        existing_vo = existing_voucno_for_note_bills(
            site, acct, note, billnos, engine=engine
        )
        if existing_vo:
            return adopt_existing_receipt_onto_note(
                settings=settings,
                acctno=acct,
                noteno=note,
                voucno=existing_vo,
                engine=engine,
            )
        # Surface stamp detail so UI does not look like a generic save failure.
        from src.receive_notes.parts9 import list_note_bills as _list_note_bills

        stamp_bits: list[str] = []
        try:
            for row in _list_note_bills(site, acct, note, engine=engine):
                bno = str(row.get("BILLNO") or "").strip()
                if bno not in missing:
                    continue
                vo = str(row.get("VOUCNO2") or "").strip()
                if vo:
                    stamp_bits.append(f"{bno}→{vo}")
        except Exception:
            stamp_bits = []
        detail = f" (already stamped {', '.join(stamp_bits)})" if stamp_bits else ""
        raise ReceiveNoteWriteError(
            f"bills unavailable: {', '.join(missing)}{detail}",
            code="already_paid" if stamp_bits else "bill_invalid",
        )

    jourmodes = {str(b.get("JOURMODE") or "1").strip() or "1" for b in bills}
    if len(jourmodes) > 1:
        raise ReceiveNoteWriteError(
            "mixed VAT/non-VAT bills — split voucher per JOURMODE",
            code="mixed_jourmode",
        )
    jourmode = jourmodes.pop()

    from src.receive_notes.parts9 import bill_open_amount

    alloc_rows: list[dict[str, Any]] = []
    billamt = 0.0
    for alloc in bill_allocations:
        bno = str(alloc.get("billno") or "").strip()
        bill = by_no[bno]
        # Cap against remaining due (DUEAMT), not full AFTERTAX — partial CASHED=M.
        open_amt = bill_open_amount(bill)
        amount = round(float(alloc.get("allocate_amt") or open_amt), 2)
        # Sale bills: positive allocate up to open amount.
        # Credit notes (ใบลดหนี้): negative open amount is a valid allocate, not a discount.
        if open_amt >= 0:
            if amount <= 0:
                raise ReceiveNoteWriteError(
                    f"allocate_amt must be > 0 for {bno}", code="validation"
                )
            if amount - open_amt > 1e-6:
                raise ReceiveNoteWriteError(
                    f"allocate_amt exceeds open amount for {bno}",
                    code="validation",
                )
            fully = amount + 1e-6 >= open_amt
        else:
            if amount >= 0:
                raise ReceiveNoteWriteError(
                    f"allocate_amt must be < 0 for credit bill {bno}",
                    code="validation",
                )
            if amount < open_amt - 1e-6:
                raise ReceiveNoteWriteError(
                    f"allocate_amt exceeds open amount for {bno}",
                    code="validation",
                )
            fully = amount - 1e-6 <= open_amt
        alloc_rows.append(
            {
                "billno": bno,
                "aftertax": open_amt,
                "allocate_amt": amount,
                "fully_paid": fully,
            }
        )
        billamt += amount

    billamt = round(billamt, 2)
    disc = float(discount or 0)
    netamt = round(billamt - disc, 2)
    # Negative BILLAMT (CN / ใบลดหนี้) is a valid note net — only reject discount overflow
    # on non-negative totals.
    if billamt >= 0 and disc - billamt > 1e-9:
        raise ReceiveNoteWriteError("discount exceeds bill amount", code="validation")

    is_refund = bool(refund) if refund is not None else netamt < -1e-9
    channel_target = round(abs(netamt), 2) if is_refund else netamt
    channel_sum = round(sum(float(l.get("chkamt") or 0) for l in brdet_lines), 2)
    if brdet_lines and abs(channel_sum - channel_target) > 0.05:
        raise ReceiveNoteWriteError(
            f"channel sum {channel_sum} != net {channel_target}",
            code="channel_mismatch",
        )
    if not brdet_lines and channel_target > 1e-9:
        raise ReceiveNoteWriteError("at least one BRDET line required", code="validation")

    cash_amt = round(
        sum(
            float(l.get("chkamt") or 0)
            for l in brdet_lines
            if str(l.get("settle_method") or "").lower() == "cash"
            or (
                not str(l.get("bankname") or "").strip()
                and not str(l.get("acctno") or "").strip()
            )
        ),
        2,
    )

    write_eng = engine or _writer_engine(settings)
    voucd = datetime.now(_BKK).replace(hour=0, minute=0, second=0, microsecond=0)
    stamped: list[str] = []

    try:
        with write_eng.begin() as conn:
            voucno = next_voucno(
                conn, jourmode=jourmode, when=voucd, acctno=acct, refund=is_refund
            )
            if note:
                header = conn.execute(
                    text(
                        """
                        SELECT TOP 1 ID, JOURMODE, BILLAMT, VOUCED, VOUCNO
                        FROM dbo.RVMAS
                        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
                          AND LTRIM(RTRIM(NOTENO)) = :noteno
                          AND NOTED = 'Y'
                          AND ISNULL(CANCELED, 'N') <> 'Y'
                        """
                    ),
                    {"acctno": acct, "noteno": note},
                ).mappings().first()
                if not header:
                    raise ReceiveNoteWriteError("note not found in KSS", code="not_found")
                if str(header.get("VOUCED") or "N").strip().upper() == "Y" or (
                    header.get("VOUCNO") or ""
                ).strip():
                    raise ReceiveNoteWriteError("note already vouchered", code="already_vouchered")
                conn.execute(
                    text(
                        """
                        UPDATE dbo.RVMAS
                        SET VOUCED = 'Y',
                            VOUCDATE = :voucd,
                            VOUCNO = :voucno,
                            RCPTNO = :voucno,
                            JOURTYPE = 'CR',
                            DISCOUNT = :discount,
                            NETAMT = :netamt,
                            PAYAMT = :netamt,
                            CHKAMT = :netamt,
                            CASHAMT = :cashamt,
                            PAID = 'Y',
                            BILLAMT = :billamt,
                            BILLCNT = :billcnt
                        WHERE ID = :id
                          AND ISNULL(VOUCED, 'N') <> 'Y'
                          AND ISNULL(LTRIM(RTRIM(VOUCNO)), '') = ''
                        """
                    ),
                    {
                        "voucd": voucd,
                        "voucno": voucno,
                        "discount": disc if disc else None,
                        "netamt": netamt,
                        "cashamt": cash_amt if cash_amt > 0 else None,
                        "billamt": billamt,
                        "billcnt": len(alloc_rows),
                        "id": header["ID"],
                    },
                )
                if conn.execute(
                    text(
                        """
                        SELECT TOP 1 ID FROM dbo.RVMAS
                        WHERE ID = :id AND LTRIM(RTRIM(VOUCNO)) = :voucno
                        """
                    ),
                    {"id": header["ID"], "voucno": voucno},
                ).first() is None:
                    raise ReceiveNoteWriteError(
                        "note already vouchered (concurrent)",
                        code="already_vouchered",
                    )

            for row in alloc_rows:
                if row["fully_paid"]:
                    _stamp_simas_paid(
                        conn,
                        acctno=acct,
                        billno=row["billno"],
                        voucno=voucno,
                        voucd=voucd,
                    )
                    stamped.append(row["billno"])

            _insert_brdet_lines(
                conn,
                jourmode=jourmode,
                voucno=voucno,
                voucd=voucd,
                brdet_lines=brdet_lines,
            )
    except ReceiveNoteWriteError:
        raise
    except Exception as exc:
        raise _map_write_exc(exc) from exc

    _ = operator
    return {
        "acctno": acct,
        "acctname": name,
        "noteno": note,
        "voucno": voucno,
        "voucdate": voucd.date().isoformat(),
        "jourmode": jourmode,
        "billamt": billamt,
        "discount": disc,
        "netamt": netamt,
        "cash_amt": cash_amt,
        "brdet_count": len(brdet_lines),
        "allocations": alloc_rows,
        "stamped_bills": stamped,
        "idempotent": False,
    }


def update_voucher_receive_meta(
    *,
    settings: ReceiveNotesSettings,
    voucno: str,
    chkdate: str | None = None,
    bankname: str | None = None,
    bank_gl: str | None = None,
    update_bank: bool = False,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Patch existing BRDET receive date / bank in place (no new voucher or Tiger touch).

    Never updates VOUCDATE, CHKAMT, CHKNO, PAYTYPE, or RVMAS amounts.
    """
    if not settings.receive_notes_write_enabled:
        raise ReceiveNoteWriteError("RECEIVE_NOTES_WRITE_ENABLED is false", code="write_disabled")

    vno = (voucno or "").strip()
    if not vno:
        raise ReceiveNoteWriteError("voucno required", code="validation")
    if not chkdate and not update_bank:
        raise ReceiveNoteWriteError("nothing to update", code="validation")

    chk_dt = None
    if chkdate is not None:
        try:
            chk_dt = datetime.strptime(str(chkdate).strip()[:10], "%Y-%m-%d")
        except ValueError as exc:
            raise ReceiveNoteWriteError("chkdate must be YYYY-MM-DD", code="validation") from exc

    write_eng = engine or _writer_engine(settings)
    try:
        with write_eng.begin() as conn:
            header = conn.execute(
                text(
                    """
                    SELECT TOP 1 ID, VOUCNO, VOUCDATE, POSTED1, POSTED2, DONE, CANCELED
                    FROM dbo.RVMAS
                    WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"voucno": vno},
            ).mappings().first()
            if not header:
                raise ReceiveNoteWriteError("voucher not found in KSS", code="not_found")

            lines = conn.execute(
                text(
                    """
                    SELECT ID, CHKDATE, CHKAMT, CHKNO, BANKNAME, ACCTNO, PAYTYPE, STATUS, DONE, CANCELED
                    FROM dbo.BRDET
                    WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                    ORDER BY CHKDATE, ID
                    """
                ),
                {"voucno": vno},
            ).mappings().all()
            if not lines:
                raise ReceiveNoteWriteError("no BRDET lines for voucher", code="not_found")

            updated = 0
            for line in lines:
                sets: list[str] = []
                params: dict[str, Any] = {"id": line["ID"]}
                if chk_dt is not None:
                    sets.append("CHKDATE = :chkdate")
                    params["chkdate"] = chk_dt
                if update_bank:
                    # Only rewrite bank fields on instrument lines that already carry a bank/GL
                    # (transfer). Cash lines stay empty; settle method / amounts untouched.
                    has_bank = bool(
                        str(line.get("BANKNAME") or "").strip()
                        or str(line.get("ACCTNO") or "").strip()
                    )
                    if has_bank:
                        sets.append("BANKNAME = :bankname")
                        sets.append("ACCTNO = :bank_gl")
                        params["bankname"] = (bankname or "").strip()[:60] or None
                        params["bank_gl"] = (bank_gl or "").strip()[:10] or None
                if not sets:
                    continue
                conn.execute(
                    text(f"UPDATE dbo.BRDET SET {', '.join(sets)} WHERE ID = :id"),
                    params,
                )
                updated += 1
            if updated == 0 and update_bank and chk_dt is None:
                raise ReceiveNoteWriteError(
                    "no transfer BRDET line to update bank",
                    code="not_editable",
                )
    except ReceiveNoteWriteError:
        raise
    except Exception as exc:
        raise _map_write_exc(exc) from exc

    return {
        "voucno": vno,
        "chkdate": chk_dt.date().isoformat() if chk_dt else None,
        "bank_updated": bool(update_bank),
        "voucdate_unchanged": True,
    }
