"""Bill book / register registry for counter sales (HQ + SYP).

Sticky device ``register_id`` maps to one of these books. Sequences are
per (branch, bookno, prefix) so parallel front-counter machines do not collide.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SaleKind = Literal["cash", "credit"]
VatKind = Literal["vat", "non_vat"]


@dataclass(frozen=True)
class SaleBook:
    branch: str
    sale_kind: SaleKind
    vat_kind: VatKind
    bookno: str
    prefix: str
    label_th: str
    register_hint: str = ""


# Locked from field PARTS9 samples + plan.
BOOKS: tuple[SaleBook, ...] = (
    # HQ cash
    SaleBook("HQ", "cash", "vat", "3", "TR", "สด VAT สมุด 3", "vat-cash"),
    SaleBook("HQ", "cash", "non_vat", "5", "5K", "สด Non-VAT สมุด 5", "reg-5"),
    SaleBook("HQ", "cash", "non_vat", "6", "6K", "สด Non-VAT สมุด 6", "reg-6"),
    SaleBook("HQ", "cash", "non_vat", "8", "8K", "สด Non-VAT สมุด 8", "reg-8"),
    # HQ credit
    SaleBook("HQ", "credit", "vat", "4", "TD", "เชื่อ VAT สมุด 4", "credit-vat"),
    SaleBook("HQ", "credit", "non_vat", "8", "8C", "เชื่อ Non-VAT สมุด 8", "credit-nv"),
    # SYP cash
    SaleBook("SYP", "cash", "vat", "3", "3TR", "สด VAT สมุด 3", "vat-cash"),
    SaleBook("SYP", "cash", "non_vat", "2", "32K", "สด Non-VAT สมุด 2", "reg-2"),
    SaleBook("SYP", "cash", "non_vat", "3", "33K", "สด Non-VAT สมุด 3", "reg-3"),
    # SYP credit (new channel — start sequences at 1)
    SaleBook("SYP", "credit", "vat", "4", "3TD", "เชื่อ VAT สมุด 4", "credit-vat"),
    SaleBook("SYP", "credit", "non_vat", "2", "32C", "เชื่อ Non-VAT สมุด 2", "credit-nv"),
)


def list_books(
    branch: str,
    *,
    sale_kind: SaleKind | None = None,
    vat_kind: VatKind | None = None,
) -> list[SaleBook]:
    br = (branch or "").strip().upper()
    out: list[SaleBook] = []
    for book in BOOKS:
        if book.branch != br:
            continue
        if sale_kind and book.sale_kind != sale_kind:
            continue
        if vat_kind and book.vat_kind != vat_kind:
            continue
        out.append(book)
    return out


def get_book(
    branch: str,
    *,
    sale_kind: SaleKind,
    vat_kind: VatKind,
    bookno: str | None = None,
    prefix: str | None = None,
) -> SaleBook | None:
    books = list_books(branch, sale_kind=sale_kind, vat_kind=vat_kind)
    if prefix:
        pref = prefix.strip().upper()
        for book in books:
            if book.prefix.upper() == pref:
                return book
    if bookno:
        bn = str(bookno).strip()
        for book in books:
            if book.bookno == bn:
                return book
    # Default: first matching book (VAT cash → TR/3TR; Non-VAT cash → busiest HQ 8 / SYP 3)
    if not books:
        return None
    if sale_kind == "cash" and vat_kind == "non_vat":
        preferred = "8" if (branch or "").upper() == "HQ" else "3"
        for book in books:
            if book.bookno == preferred:
                return book
    return books[0]


def books_payload(branch: str, sale_kind: SaleKind) -> list[dict]:
    return [
        {
            "branch": b.branch,
            "sale_kind": b.sale_kind,
            "vat_kind": b.vat_kind,
            "bookno": b.bookno,
            "prefix": b.prefix,
            "label_th": b.label_th,
            "register_hint": b.register_hint,
        }
        for b in list_books(branch, sale_kind=sale_kind)
    ]


def jourmode_for(vat_kind: VatKind) -> str:
    return "1" if vat_kind == "vat" else "2"


def cashed_for(sale_kind: SaleKind) -> str:
    return "Y" if sale_kind == "cash" else "N"
