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


def test_po_vendor_pool_kcy_vat_pair_both_directions():
    """KCY (non-VAT) and 7KCY (VAT) share PO pool; bill acct stays the selection."""
    db_v2.set_vendor_po_groups_for_tests({"KCY": "7KCY", "7KCY": "7KCY"})
    assert db_v2.po_vendor_pool("KCY") == ["7KCY", "KCY"]
    assert db_v2.po_vendor_pool("7KCY") == ["7KCY", "KCY"]
    assert db_v2.po_vendor_pool("kcy") == ["7KCY", "KCY"]
    db_v2.set_vendor_po_groups_for_tests(None)


def test_po_vendor_pool_bim_joins_lk_group():
    """7BIM shares the 7LK PO pool with LK; bill acct stays the selection."""
    db_v2.set_vendor_po_groups_for_tests({"7LK": "7LK", "LK": "7LK", "7BIM": "7LK"})
    assert db_v2.po_vendor_pool("7BIM") == ["7BIM", "7LK", "LK"]
    assert db_v2.po_vendor_pool("7LK") == ["7BIM", "7LK", "LK"]
    assert db_v2.po_vendor_pool("LK") == ["7BIM", "7LK", "LK"]
    assert db_v2.po_vendor_pool("7bim") == ["7BIM", "7LK", "LK"]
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


def test_list_open_lines_bim_lk_share_pos(monkeypatch):
    db_v2.set_vendor_po_groups_for_tests({"7LK": "7LK", "LK": "7LK", "7BIM": "7LK"})
    monkeypatch.setattr(
        iclow_open,
        "fetch_incoming_lines",
        lambda: [
            {"iclow_id": 21, "vendor": "7LK", "docno": "HP-LK", "bcode": "A", "qty": 1},
            {"iclow_id": 22, "vendor": "LK", "docno": "HP-LKN", "bcode": "B", "qty": 2},
            {"iclow_id": 23, "vendor": "7BIM", "docno": "HP-BIM", "bcode": "C", "qty": 3},
            {"iclow_id": 99, "vendor": "OTHER", "docno": "HP9", "bcode": "Z", "qty": 9},
        ],
    )
    monkeypatch.setattr(iclow_open, "fetch_vendor_cards", lambda accts: {})
    monkeypatch.setattr(iclow_open, "_enrich_costs", lambda rows: rows)

    as_bim = iclow_open.list_open_lines(acctno="7BIM")
    assert sorted(r["iclow_id"] for r in as_bim) == [21, 22, 23]
    assert {r["vendor"] for r in as_bim} == {"7LK", "LK", "7BIM"}

    as_lk = iclow_open.list_open_lines(acctno="7LK")
    assert sorted(r["iclow_id"] for r in as_lk) == [21, 22, 23]
    db_v2.set_vendor_po_groups_for_tests(None)


def test_list_open_lines_kcy_cross_code_both_directions(monkeypatch):
    """Example POs: 7KCY HP6912-9522; KCY HP6912-0A2A / HP6912-41BA."""
    db_v2.set_vendor_po_groups_for_tests({"KCY": "7KCY", "7KCY": "7KCY"})
    monkeypatch.setattr(
        iclow_open,
        "fetch_incoming_lines",
        lambda: [
            {"iclow_id": 10, "vendor": "7KCY", "docno": "HP6912-9522", "bcode": "A", "qty": 1},
            {"iclow_id": 11, "vendor": "KCY", "docno": "HP6912-0A2A", "bcode": "B", "qty": 2},
            {"iclow_id": 12, "vendor": "KCY", "docno": "HP6912-41BA", "bcode": "C", "qty": 3},
            {"iclow_id": 99, "vendor": "OTHER", "docno": "HP9", "bcode": "Z", "qty": 9},
        ],
    )
    monkeypatch.setattr(iclow_open, "fetch_vendor_cards", lambda accts: {})
    monkeypatch.setattr(iclow_open, "_enrich_costs", lambda rows: rows)

    as_7kcy = iclow_open.list_open_lines(acctno="7KCY")
    assert sorted(r["iclow_id"] for r in as_7kcy) == [10, 11, 12]
    assert {r["docno"] for r in as_7kcy} == {"HP6912-9522", "HP6912-0A2A", "HP6912-41BA"}

    as_kcy = iclow_open.list_open_lines(acctno="KCY")
    assert sorted(r["iclow_id"] for r in as_kcy) == [10, 11, 12]
    assert {r["vendor"] for r in as_kcy} == {"7KCY", "KCY"}
    db_v2.set_vendor_po_groups_for_tests(None)


def test_open_pos_payload_kcy_reports_pool_both_directions(monkeypatch):
    db_v2.set_vendor_po_groups_for_tests({"KCY": "7KCY", "7KCY": "7KCY"})
    monkeypatch.setattr(
        service,
        "list_open_pos",
        lambda acctno="": [{"po_docno": "HP6912-9522", "vendor": "7KCY", "line_count": 1}],
    )
    from_kcy = service.open_pos_payload(acctno="KCY")
    assert from_kcy["bill_vendor"] == "KCY"
    assert from_kcy["po_vendor_pool"] == ["7KCY", "KCY"]

    monkeypatch.setattr(
        service,
        "list_open_pos",
        lambda acctno="": [
            {"po_docno": "HP6912-0A2A", "vendor": "KCY", "line_count": 1},
            {"po_docno": "HP6912-41BA", "vendor": "KCY", "line_count": 1},
        ],
    )
    from_7 = service.open_pos_payload(acctno="7KCY")
    assert from_7["bill_vendor"] == "7KCY"
    assert from_7["po_vendor_pool"] == ["7KCY", "KCY"]
    assert from_7["count"] == 2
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


def test_open_pos_payload_bim_reports_lk_pool(monkeypatch):
    db_v2.set_vendor_po_groups_for_tests({"7LK": "7LK", "LK": "7LK", "7BIM": "7LK"})
    monkeypatch.setattr(
        service,
        "list_open_pos",
        lambda acctno="": [{"po_docno": "HP-LK", "vendor": "7LK", "line_count": 1}],
    )
    out = service.open_pos_payload(acctno="7BIM")
    assert out["bill_vendor"] == "7BIM"
    assert out["po_vendor_pool"] == ["7BIM", "7LK", "LK"]
    assert out["count"] == 1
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
