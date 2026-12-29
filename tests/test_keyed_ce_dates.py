"""Shared keyed-date parser: พ.ศ. or ค.ศ. in, always ค.ศ. ISO out."""

from __future__ import annotations

from datetime import date

import pytest

from src.utils.dates import KeyedDateError, normalize_keyed_ce_iso, parse_keyed_ce_date


TODAY = date(2026, 12, 29)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2026-09-29", "2026-09-29"),
        ("2569-09-29", "2026-09-29"),
        ("29/09/2026", "2026-09-29"),
        ("29/09/2569", "2026-09-29"),
        ("2026-09-29T00:00:00", "2026-09-29"),
        (None, None),
        ("", None),
    ],
)
def test_normalize_accepts_buddhist_or_ce(raw, expected):
    assert normalize_keyed_ce_iso(raw, today=TODAY) == expected


@pytest.mark.parametrize(
    "raw",
    ["0069-09-29", "2026-13-01", "2079-12-31", "3112-09-29", "29-09-2026", "not-a-date"],
)
def test_abnormal_dates_are_refused(raw):
    with pytest.raises(KeyedDateError):
        parse_keyed_ce_date(raw, today=TODAY)


def test_create_draft_stores_buddhist_bill_date_as_ce(monkeypatch):
    from types import SimpleNamespace

    from src.hq_receive import db, db_v2, service

    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    cfg = SimpleNamespace(
        write_enabled=False,
        hq_receive_require_supabase=False,
        hq_receive_period_lock_through="",
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)
    db._MEMORY.clear()
    saved = service.create_draft(
        {
            "vendor_acctno": "7PB",
            "vendor_billno": "INV-BE",
            "vendor_bill_date": "29/09/2569",
            "receive_date": "2569-09-30",
            "vat_mode": "inclusive",
            "doc_type": "tax_invoice",
            "bill_net": 10.0,
            "lines": [
                {
                    "bcode": "A1",
                    "descr": "alpha",
                    "ui": "ชิ้น",
                    "bill_qty": 1,
                    "received_qty": 1,
                    "entry_mode": "price",
                    "bill_price": 10,
                }
            ],
        },
        actor="tester",
    )
    assert saved["vendor_bill_date"] == "2026-09-29"
    assert saved["receive_date"] == "2026-09-30"
    assert saved["doc_date"] == "2026-09-29"
    db._MEMORY.clear()
