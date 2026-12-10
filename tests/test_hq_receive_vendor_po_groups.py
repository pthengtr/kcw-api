"""Vendor PO share groups: expand open-PO lookup; bill vendor stays selected."""

from __future__ import annotations

from src.hq_receive import db_v2, iclow_open, service


def test_po_vendor_pool_singleton_and_group():
    db_v2.set_vendor_po_groups_for_tests({"7SCL": "7SCL", "7SCL5": "7SCL"})
    assert db_v2.po_vendor_pool("7SCL") == ["7SCL", "7SCL5"]
    assert db_v2.po_vendor_pool("7scl5") == ["7SCL", "7SCL5"]
    assert db_v2.po_vendor_pool("7TYI") == ["7TYI"]
    assert db_v2.po_vendor_pool("") == []
    db_v2.set_vendor_po_groups_for_tests(None)


def test_list_open_lines_includes_sibling_vendor_pos(monkeypatch):
    db_v2.set_vendor_po_groups_for_tests({"7SCL": "7SCL", "7SCL5": "7SCL"})
    monkeypatch.setattr(
        iclow_open,
        "fetch_incoming_lines",
        lambda: [
            {"iclow_id": 1, "vendor": "7SCL", "docno": "HP1", "bcode": "A", "qty": 2},
            {"iclow_id": 2, "vendor": "7SCL5", "docno": "HP2", "bcode": "B", "qty": 1},
            {"iclow_id": 3, "vendor": "7TYI", "docno": "HP3", "bcode": "C", "qty": 9},
        ],
    )
    monkeypatch.setattr(iclow_open, "fetch_vendor_cards", lambda accts: {})
    monkeypatch.setattr(iclow_open, "_enrich_costs", lambda rows: rows)

    # Selecting bill vendor 7SCL5 still sees PO stamped under 7SCL.
    rows = iclow_open.list_open_lines(acctno="7SCL5")
    assert sorted(r["iclow_id"] for r in rows) == [1, 2]
    assert {r["vendor"] for r in rows} == {"7SCL", "7SCL5"}

    only = iclow_open.list_open_lines(acctno="7TYI")
    assert [r["iclow_id"] for r in only] == [3]
    db_v2.set_vendor_po_groups_for_tests(None)


def test_list_open_vendors_surfaces_sibling_without_own_lines(monkeypatch):
    db_v2.set_vendor_po_groups_for_tests({"7SCL": "7SCL", "7SCL5": "7SCL"})
    monkeypatch.setattr(
        iclow_open,
        "fetch_incoming_lines",
        lambda: [
            {
                "iclow_id": 1,
                "vendor": "7SCL",
                "docno": "HP1",
                "bcode": "A",
                "qty": 2,
                "vendor_name": "SCL Co",
            },
        ],
    )
    monkeypatch.setattr(
        iclow_open,
        "fetch_vendor_cards",
        lambda accts: {"7SCL5": {"name": "SCL VAT5"}},
    )
    monkeypatch.setattr(iclow_open, "_enrich_costs", lambda rows: rows)

    vendors = {v["acctno"]: v for v in iclow_open.list_open_vendors()}
    assert vendors["7SCL"]["line_count"] == 1
    assert vendors["7SCL"]["po_shared"] is True
    assert vendors["7SCL5"]["line_count"] == 0
    assert vendors["7SCL5"]["po_shared"] is True
    assert vendors["7SCL5"]["name"] == "SCL VAT5"
    db_v2.set_vendor_po_groups_for_tests(None)


def test_open_pos_payload_reports_pool(monkeypatch):
    db_v2.set_vendor_po_groups_for_tests({"7SCL": "7SCL", "7SCL5": "7SCL"})
    monkeypatch.setattr(
        service,
        "list_open_pos",
        lambda acctno="": [{"po_docno": "HP1", "vendor": "7SCL", "line_count": 1}],
    )
    out = service.open_pos_payload(acctno="7SCL5")
    assert out["bill_vendor"] == "7SCL5"
    assert out["po_vendor_pool"] == ["7SCL", "7SCL5"]
    assert out["count"] == 1
    db_v2.set_vendor_po_groups_for_tests(None)
