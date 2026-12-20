"""Bill book / register registry for counter sales (HQ + SYP).

HQ always BOOKNO 0; SYP always BOOKNO 3. Prefix distinguishes VAT vs Non-VAT
and cash vs credit. Sequences are per (branch, bookno, prefix).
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


# Locked: HQ book 0, SYP book 3; prefixes carry channel.
BOOKS: tuple[SaleBook, ...] = (
    # HQ — BOOKNO 0
    SaleBook("HQ", "cash", "vat", "0", "TR", "สด VAT TR", "vat-cash"),
    SaleBook("HQ", "cash", "non_vat", "0", "0K", "สด Non-VAT 0K", "nv-cash"),
    SaleBook("HQ", "credit", "vat", "0", "TD", "เชื่อ VAT TD", "vat-credit"),
    SaleBook("HQ", "credit", "non_vat", "0", "0C", "เชื่อ Non-VAT 0C", "nv-credit"),
    # SYP — BOOKNO 3
    SaleBook("SYP", "cash", "vat", "3", "3TR", "สด VAT 3TR", "vat-cash"),
    SaleBook("SYP", "cash", "non_vat", "3", "3K", "สด Non-VAT 3K", "nv-cash"),
    SaleBook("SYP", "credit", "vat", "3", "3TD", "เชื่อ VAT 3TD", "vat-credit"),
    SaleBook("SYP", "credit", "non_vat", "3", "3C", "เชื่อ Non-VAT 3C", "nv-credit"),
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
    return books[0] if books else None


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
