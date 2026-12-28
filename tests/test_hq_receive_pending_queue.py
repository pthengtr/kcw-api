"""รอจัดการ must list every unmatched ใบส่งของ, including notes older than 400 receipts."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, doctax, service


@pytest.fixture
def memory(monkeypatch):
    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    cfg = SimpleNamespace(
        write_enabled=False,
        hq_receive_require_supabase=False,
        hq_receive_period_lock_through="",
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(db_v2, "get_hq_receive_settings", lambda: cfg)
    db._MEMORY.clear()
    db._MEMORY_CREDIT_NOTES.clear()
    db._MEMORY_CLAIMS.clear()
    db._MEMORY_DISCREPANCIES.clear()
    db_v2._MEMORY_TAX_ALLOC.clear()
    db_v2._MEMORY_TAX_DOCS.clear()
    db_v2._MEMORY_FOLLOWUPS.clear()
    yield db
    db._MEMORY.clear()
    db._MEMORY_CREDIT_NOTES.clear()
    db._MEMORY_CLAIMS.clear()
    db._MEMORY_DISCREPANCIES.clear()
    db_v2._MEMORY_TAX_ALLOC.clear()
    db_v2._MEMORY_TAX_DOCS.clear()
    db_v2._MEMORY_FOLLOWUPS.clear()


def _seed_receipt(
    *,
    rid: str,
    updated_at: str,
    doc_type: str = "tax_invoice",
    vendor_acctno: str = "V1",
    vendor_billno: str = "",
    pimas_billno: str = "",
    net: float = 100.0,
    status: str = "confirmed",
) -> None:
    db._MEMORY[rid] = {
        "receipt_id": rid,
        "short_id": rid[-8:].upper(),
        "status": status,
        "vendor_acctno": vendor_acctno,
        "vendor_name": f"Vendor {vendor_acctno}",
        "vendor_billno": vendor_billno or rid,
        "kcw_billno": pimas_billno or rid,
        "pimas_billno": pimas_billno or rid,
        "receive_date": updated_at[:10],
        "updated_at": updated_at,
        "created_at": updated_at,
        "net": net,
        "doc_type": doc_type,
        "lines": [
            {
                "line_no": 10,
                "bcode": "P1",
                "descr": "part",
                "ui": "ชิ้น",
                "received_qty": 1,
                "qty": 1,
                "amount": net,
                "cost": net,
                "status": "ok",
            }
        ],
    }


def test_list_confirmed_delivery_notes_includes_old_rows(memory):
    _seed_receipt(
        rid="do-old",
        updated_at="2026-01-02T00:00:00+00:00",
        doc_type="delivery_note",
        vendor_acctno="7OLD",
        vendor_billno="DO-OLD-001",
        pimas_billno="GR-OLD-001",
    )
    for i in range(401):
        _seed_receipt(
            rid=f"tax-{i:03d}",
            updated_at=f"2026-12-{(i % 28) + 1:02d}T{i % 24:02d}:00:00+00:00",
            doc_type="tax_invoice",
            vendor_billno=f"INV-{i:03d}",
        )
    recent = db.list_history(limit=400)
    assert all(r["receipt_id"] != "do-old" for r in recent)

    notes = db.list_confirmed_delivery_notes()
    assert [r["receipt_id"] for r in notes] == ["do-old"]
    by_vendor = db.list_confirmed_delivery_notes(vendor_acctno="7OLD")
    assert [r["receipt_id"] for r in by_vendor] == ["do-old"]
    assert db.list_confirmed_delivery_notes(vendor_acctno="V1") == []


def test_queue_shows_old_unmatched_delivery_note_beyond_recent_window(memory):
    _seed_receipt(
        rid="do-old",
        updated_at="2026-01-02T00:00:00+00:00",
        doc_type="delivery_note",
        vendor_acctno="7OLD",
        vendor_billno="DO-OLD-001",
        pimas_billno="GR-OLD-001",
        net=250.0,
    )
    for i in range(401):
        _seed_receipt(
            rid=f"tax-{i:03d}",
            updated_at=f"2026-12-{(i % 28) + 1:02d}T{i % 24:02d}:00:00+00:00",
            vendor_billno=f"INV-{i:03d}",
        )

    out = doctax.queue_payload(status="open", kind="pending_tax_inv")
    ids = [i["id"] for i in out["queue"]]
    assert "do-old" in ids
    assert out["counts"]["pending_tax_inv"] == 1

    search = doctax.queue_payload(status="open", q="DO-OLD-001")
    assert [i["id"] for i in search["queue"]] == ["do-old"]
    by_gr = doctax.queue_payload(status="open", q="GR-OLD-001")
    assert [i["id"] for i in by_gr["queue"]] == ["do-old"]


def test_queue_search_and_pagination_stay_on_server(memory):
    for i in range(35):
        _seed_receipt(
            rid=f"do-{i:02d}",
            updated_at=f"2026-06-{(i % 28) + 1:02d}T12:00:00+00:00",
            doc_type="delivery_note",
            vendor_acctno="7PAGE",
            vendor_billno=f"DO-PAGE-{i:02d}",
            pimas_billno=f"GR-PAGE-{i:02d}",
            net=10.0 + i,
        )
    page1 = doctax.queue_payload(
        status="open", kind="pending_tax_inv", page=1, page_size=30
    )
    page2 = doctax.queue_payload(
        status="open", kind="pending_tax_inv", page=2, page_size=30
    )
    assert page1["total"] == 35
    assert page1["page_size"] == 30
    assert len(page1["queue"]) == 30
    assert len(page2["queue"]) == 5
    assert {i["id"] for i in page1["queue"]}.isdisjoint({i["id"] for i in page2["queue"]})

    found = doctax.queue_payload(status="open", q="GR-PAGE-00", page=1, page_size=30)
    assert [i["id"] for i in found["queue"]] == ["do-00"]
    assert found["total"] == 1


def test_open_do_lists_every_unmatched_note_for_vendor(memory):
    _seed_receipt(
        rid="do-old",
        updated_at="2026-01-02T00:00:00+00:00",
        doc_type="delivery_note",
        vendor_acctno="7OLD",
        vendor_billno="DO-OLD-001",
        pimas_billno="GR-OLD-001",
        net=250.0,
    )
    _seed_receipt(
        rid="do-new",
        updated_at="2026-12-20T00:00:00+00:00",
        doc_type="delivery_note",
        vendor_acctno="7OLD",
        vendor_billno="DO-NEW-001",
        pimas_billno="GR-NEW-001",
        net=80.0,
    )
    for i in range(401):
        _seed_receipt(
            rid=f"tax-{i:03d}",
            updated_at=f"2026-12-{(i % 28) + 1:02d}T{i % 24:02d}:00:00+00:00",
            vendor_acctno="7OLD",
            vendor_billno=f"INV-{i:03d}",
        )

    docs = doctax.open_do_payload(vendor_acctno="7OLD")["do_receipts"]
    ids = {d["receipt_id"] for d in docs}
    assert ids == {"do-old", "do-new"}
    old = next(d for d in docs if d["receipt_id"] == "do-old")
    assert old["remaining_net"] == 250.0
    assert old["lines"][0]["remaining_qty"] == 1
