"""Delivery-note GR (JOURMODE=2) + tax invoice JOURMODE=0 match."""
from __future__ import annotations

import contextlib
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.hq_receive.guards import HqReceiveError
from src.hq_receive.writers.receive_pimas import is_delivery_note, plan_receive, _is_vat


def _do_receipt(**overrides):
    base = {
        "doc_type": "delivery_note",
        "vat_mode": "inclusive",
        "vendor_acctno": "7SKW",
        "vendor_name": "สงวนวงศ์",
        "vendor_billno": "GRDS6912/149",
        "bill_net": 4740.0,
        "pay_method": "credit",
        "lines": [
            {
                "line_no": 10,
                "bcode": "12050470",
                "descr": "ชุดกรอง",
                "bill_qty": 5,
                "received_qty": 5,
                "qty": 5,
                "entry_total_inc_vat": 2400.0,
                "status": "ok",
            },
            {
                "line_no": 20,
                "bcode": "12052365",
                "descr": "เพลา",
                "bill_qty": 1,
                "received_qty": 1,
                "qty": 1,
                "entry_total_inc_vat": 540.0,
                "status": "ok",
            },
            {
                "line_no": 30,
                "bcode": "12053375",
                "descr": "คันเร่ง",
                "bill_qty": 4,
                "received_qty": 4,
                "qty": 4,
                "entry_total_inc_vat": 1800.0,
                "status": "ok",
            },
        ],
    }
    base.update(overrides)
    return base


def test_delivery_note_forces_non_vat_for_parts9():
    assert is_delivery_note({"doc_type": "delivery_note"}) is True
    assert _is_vat(310.09, {"doc_type": "delivery_note", "vat_mode": "inclusive"}) is False
    assert _is_vat(310.09, {"doc_type": "tax_invoice", "vat_mode": "inclusive"}) is True


def test_plan_receive_delivery_note_is_gr_shape():
    plan = plan_receive(_do_receipt())
    assert plan["is_delivery_note_gr"] is True
    assert plan["tax"] == 0.0
    assert abs(plan["beforetax"] - plan["aftertax"]) < 0.01
    # Overlay still knows expected VAT from inclusive key-in.
    assert plan["overlay_tax"] > 0
    assert abs(plan["overlay_aftertax"] - 4740.0) < 0.05


def test_plan_receive_tax_invoice_still_vat():
    r = _do_receipt(doc_type="tax_invoice")
    plan = plan_receive(r)
    assert plan.get("is_delivery_note_gr") is False
    assert plan["tax"] > 0
    assert abs(plan["aftertax"] - 4740.0) < 0.05


def test_create_tax_invoice_posts_jm0_and_stores_line_allocations():
    from src.hq_receive import doctax

    rid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    receipt = {
        "receipt_id": rid,
        "status": "confirmed",
        "doc_type": "delivery_note",
        "vendor_acctno": "7SKW",
        "vendor_name": "สงวนวงศ์",
        "pimas_billno": "GRDS6912/149",
        "vendor_billno": "GRDS6912/149",
        "net": 4740.0,
        "lines": [
            {
                "line_no": 10,
                "bcode": "12050470",
                "descr": "ชุดกรอง",
                "received_qty": 5,
                "qty": 5,
                "cost": 448.5981,
                "unit_cost_4dp": 448.5981,
                "amount": 2242.99,
                "ui": "ชุด",
                "mtp": 1,
            },
            {
                "line_no": 20,
                "bcode": "12052365",
                "descr": "เพลา",
                "received_qty": 1,
                "qty": 1,
                "cost": 504.6729,
                "unit_cost_4dp": 504.6729,
                "amount": 504.67,
                "ui": "หน่วย",
                "mtp": 1,
            },
        ],
    }

    posted = {}

    def fake_post(plan, *, operator):
        posted["plan"] = plan
        posted["operator"] = operator
        return {
            **plan,
            "status": "posted",
            "pimas_billno": plan["tax_inv_no"],
            "jourmode": "0",
        }

    with patch.object(doctax.db, "get_receipts_batch", return_value={rid: receipt}), \
         patch.object(doctax.db_v2, "tax_overlay_in_memory", return_value=True), \
         patch.object(doctax.db_v2, "list_vendor_tax_docs", return_value=[]), \
         patch.object(doctax.db_v2, "list_tax_allocations_checked", return_value=[]), \
         patch("src.hq_receive.writers.tax_invoice_pimas.find_vendor_jm0", return_value=[]), \
         patch.object(doctax.db_v2, "save_tax_invoice_doc", side_effect=lambda p: {**p, "tax_doc_id": "td1"}), \
         patch.object(doctax.db_v2, "save_tax_allocations", return_value=[]) as save_alloc, \
         patch.object(doctax.db_v2, "save_follow_up") as save_fu, \
         patch(
             "src.hq_receive.writers.tax_invoice_pimas.post_tax_invoice_jm0",
             side_effect=fake_post,
         ), \
         patch(
             "src.hq_receive.writers.tax_invoice_pimas.plan_tax_invoice_jm0",
             side_effect=lambda **kw: {
                 "tax_inv_no": kw["tax_inv_no"],
                 "vendor_acctno": kw["vendor_acctno"],
                 "vendor_name": kw["vendor_name"],
                 "tax_inv_date": kw["tax_inv_date"],
                 "beforetax": kw["doc_base"],
                 "tax": kw["doc_vat"],
                 "aftertax": kw["doc_net"],
                 "source_gr_billno": kw["source_gr_billno"],
                 "lines": kw["lines"],
             },
         ):
        out = doctax.create_tax_invoice(
            vendor_acctno="7SKW",
            tax_inv_no="IV-PARTIAL-8",
            tax_inv_date="2026-12-18",
            received_date="2026-12-18",
            doc_base=2000.0,
            doc_vat=140.0,
            doc_net=2140.0,
            receipt_ids=[rid],
            actor="tester",
            line_allocations=[{"receipt_id": rid, "line_no": 10, "qty": 4}],
            accept_variance=True,
        )

    assert out["parts9"]["jourmode"] == "0"
    assert posted["plan"]["source_gr_billno"] == "GRDS6912/149"
    assert len(posted["plan"]["lines"]) == 1
    assert posted["plan"]["lines"][0]["bcode"] == "12050470"
    assert posted["plan"]["lines"][0]["qty"] == 4
    assert save_alloc.called
    [alloc_payload] = save_alloc.call_args[0][0]
    assert alloc_payload["line_allocations"][0]["qty"] == 4
    # Partial vs full DO remaining → variance follow-up
    assert save_fu.called or out.get("variance") is True


def test_tax_qty_overflow_refused():
    from src.hq_receive import doctax

    rid = "bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee"
    receipt = {
        "receipt_id": rid,
        "status": "confirmed",
        "doc_type": "delivery_note",
        "vendor_acctno": "7SKW",
        "pimas_billno": "GRDS6912/149",
        "net": 100.0,
        "lines": [
            {
                "line_no": 10,
                "bcode": "12050470",
                "received_qty": 5,
                "qty": 5,
                "cost": 10,
                "amount": 50,
            }
        ],
    }
    with patch.object(doctax.db, "get_receipts_batch", return_value={rid: receipt}), \
         patch.object(doctax.db_v2, "tax_overlay_in_memory", return_value=True), \
         patch.object(doctax.db_v2, "list_vendor_tax_docs", return_value=[]), \
         patch.object(doctax.db_v2, "list_tax_allocations_checked", return_value=[]), \
         patch("src.hq_receive.writers.tax_invoice_pimas.find_vendor_jm0", return_value=[]):
        with pytest.raises(HqReceiveError) as ei:
            doctax.create_tax_invoice(
                vendor_acctno="7SKW",
                tax_inv_no="X1",
                tax_inv_date=None,
                received_date=None,
                doc_base=100,
                doc_vat=7,
                doc_net=107,
                receipt_ids=[rid],
                line_allocations=[{"receipt_id": rid, "line_no": 10, "qty": 9}],
            )
    assert ei.value.code == "tax_qty_overflow"


def _kcy_receipt(rid, billno, net, lines):
    return {
        "receipt_id": rid,
        "status": "confirmed",
        "doc_type": "delivery_note",
        "vendor_acctno": "7KCY",
        "vendor_name": "KCY",
        "pimas_billno": billno,
        "vendor_billno": billno,
        "receive_date": "2026-10-26",
        "net": net,
        "lines": [
            {
                "line_no": (i + 1) * 10,
                "bcode": bcode,
                "received_qty": qty,
                "qty": qty,
                "cost": round(amount / qty, 4),
                "unit_cost_4dp": round(amount / qty, 4),
                "amount": amount,
                "status": "ok",
            }
            for i, (bcode, qty, amount) in enumerate(lines)
        ],
    }


@pytest.fixture
def kcy(monkeypatch):
    """Two open 7KCY delivery notes on in-memory overlay; the PARTS9 post is only recorded."""
    from src.hq_receive import doctax
    from src.hq_receive.writers import tax_invoice_pimas

    receipts = {
        "r1": _kcy_receipt("r1", "GR26100351", 3060.0, [("A1", 2, 1859.81), ("A2", 1, 1000.0)]),
        "r2": _kcy_receipt("r2", "GR26100429", 13100.0, [("B1", 4, 12243.0)]),
    }
    posted: list[dict] = []

    def fake_post(plan, *, operator):
        posted.append(plan)
        return {"status": "posted", "pimas_billno": plan["tax_inv_no"], "jourmode": "0"}

    def fake_find(*, tax_inv_no, gr_billnos, bcodes, **_kw):
        """What PARTS9 would answer for the invoices posted so far."""
        docs = []
        for plan in posted:
            qty: dict[str, float] = {}
            for ln in plan["lines"]:
                qty[ln["bcode"]] = qty.get(ln["bcode"], 0) + ln["qty"]
            doc = {
                "billno": plan["tax_inv_no"], "tax_inv_date": plan["tax_inv_date"],
                "beforetax": plan["beforetax"], "tax": plan["tax"], "aftertax": plan["aftertax"],
                "po": plan["source_gr_billno"], "more_grs": len(plan["source_gr_billnos"]) - 1,
                "qty_by_bcode": qty,
            }
            if (
                doc["billno"] == tax_inv_no
                or doc["po"] in gr_billnos
                or (doc["more_grs"] and set(bcodes) & set(qty))
            ):
                docs.append(doc)
        return docs

    monkeypatch.setattr(tax_invoice_pimas, "find_vendor_jm0", fake_find)
    monkeypatch.setattr(
        doctax.db_v2, "get_hq_receive_settings",
        lambda: SimpleNamespace(write_enabled=False, hq_receive_require_supabase=False),
    )
    monkeypatch.setattr(doctax.db_v2, "_use_memory", lambda: True)
    monkeypatch.setattr(doctax.db_v2, "_MEMORY_TAX_DOCS", {})
    monkeypatch.setattr(doctax.db_v2, "_MEMORY_TAX_ALLOC", [])
    monkeypatch.setattr(doctax.db_v2, "_MEMORY_FOLLOWUPS", {})
    monkeypatch.setattr(
        doctax.db, "get_receipts_batch",
        lambda ids, **kw: {i: receipts[i] for i in ids if i in receipts},
    )
    monkeypatch.setattr(
        doctax.db,
        "list_confirmed_delivery_notes",
        lambda **kw: [
            r for r in receipts.values()
            if not kw.get("vendor_acctno")
            or str(r.get("vendor_acctno") or "") == str(kw.get("vendor_acctno") or "")
        ],
    )
    monkeypatch.setattr(tax_invoice_pimas, "post_tax_invoice_jm0", fake_post)

    def create(allocs, net, **kw):
        vat = round(net - net / 1.07, 2)
        return doctax.create_tax_invoice(**{
            "vendor_acctno": "7KCY",
            "tax_inv_no": "KF26110029",
            "tax_inv_date": "2026-11-30",
            "received_date": "2026-12-28",
            "doc_base": round(net - vat, 2),
            "doc_vat": vat,
            "doc_net": net,
            "receipt_ids": list(dict.fromkeys(a[0] for a in allocs)),
            "line_allocations": [{"receipt_id": r, "line_no": n, "qty": q} for r, n, q in allocs],
            **kw,
        })

    return SimpleNamespace(doctax=doctax, receipts=receipts, posted=posted, create=create)


ALL_KCY = [("r1", 10, 2), ("r1", 20, 1), ("r2", 10, 4)]


def test_one_tax_invoice_closes_many_delivery_notes(kcy):
    out = kcy.create(ALL_KCY, 16160.0)

    assert len(kcy.posted) == 1  # one invoice = one PARTS9 document
    plan = kcy.posted[0]
    assert plan["source_gr_billnos"] == ["GR26100351", "GR26100429"]
    assert [ln["bcode"] for ln in plan["lines"]] == ["A1", "A2", "B1"]
    assert (plan["beforetax"], plan["tax"], plan["aftertax"]) == (15102.8, 1057.2, 16160.0)
    assert out["variance"] is False and out["matched_net"] == 16160.0
    assert {a["receipt_id"]: a["allocated_net"] for a in out["allocations"]} == {"r1": 3060.0, "r2": 13100.0}
    # Balances are inc-VAT, so fully matched DOs leave the queue (no 7% left over).
    assert kcy.doctax.open_do_payload(vendor_acctno="7KCY")["do_receipts"] == []
    assert kcy.doctax.db_v2.list_follow_ups() == []


def test_partial_qty_then_rest_closes_exactly(kcy):
    first = kcy.create([("r2", 10, 3)], 9825.0)
    assert first["variance"] is False and first["matched_net"] == 9825.0
    row = next(d for d in kcy.doctax.open_do_payload(vendor_acctno="7KCY")["do_receipts"]
               if d["receipt_id"] == "r2")
    assert row["remaining_net"] == 3275.0 and row["lines"][0]["remaining_qty"] == 1
    kcy.create([("r2", 10, 1)], 3275.0, tax_inv_no="KF2")
    assert [d["receipt_id"] for d in kcy.doctax.open_do_payload(vendor_acctno="7KCY")["do_receipts"]] == ["r1"]


def test_amount_mismatch_is_refused_before_any_write(kcy):
    with pytest.raises(HqReceiveError) as ei:
        kcy.create(ALL_KCY, 151020.28)
    assert ei.value.code == "tax_amount_mismatch"
    assert ei.value.extra["matched_net"] == 16160.0
    assert kcy.posted == [] and kcy.doctax.db_v2.list_tax_invoice_docs() == []

    out = kcy.create(ALL_KCY, 151020.28, accept_variance=True)
    assert out["variance"] is True
    assert kcy.posted[0]["aftertax"] == 151020.28
    assert [f["kind"] for f in kcy.doctax.db_v2.list_follow_ups()] == ["amount_variance"]


@pytest.mark.parametrize(
    "change, allocs, kw, code",
    [
        ({}, [("r2", 10, 3), ("r2", 10, 3)], {}, "tax_qty_overflow"),
        ({}, [("r2", 10, 4)], {"receipt_ids": ["r1", "r2"]}, "tax_receipt_no_qty"),
        ({}, ALL_KCY, {"doc_vat": 1.0}, "tax_doc_total"),
        ({"vendor_acctno": "7SKW"}, ALL_KCY, {}, "tax_vendor_mismatch"),
        ({"doc_type": "tax_invoice"}, ALL_KCY, {}, "not_open_delivery_note"),
        ({"status": "editing"}, ALL_KCY, {}, "not_open_delivery_note"),
    ],
)
def test_bad_multi_match_refused(kcy, change, allocs, kw, code):
    kcy.receipts["r2"].update(change)
    with pytest.raises(HqReceiveError) as ei:
        kcy.create(allocs, 16160.0, **kw)
    assert ei.value.code == code
    assert kcy.posted == []


def test_buddhist_year_invoice_date_is_saved_as_ce(kcy):
    """7KCY KF26110029: a 2569 date overflowed PARTS9 smalldatetime and rolled back the post."""
    out = kcy.create(ALL_KCY, 16160.0, tax_inv_date="2569-11-30")
    assert kcy.posted[0]["tax_inv_date"] == "2026-11-30"
    assert out["tax_inv_date"] == "2026-11-30"


def test_dmy_buddhist_invoice_date_is_saved_as_ce(kcy):
    out = kcy.create(ALL_KCY, 16160.0, tax_inv_date="30/11/2569")
    assert kcy.posted[0]["tax_inv_date"] == "2026-11-30"
    assert out["tax_inv_date"] == "2026-11-30"


@pytest.mark.parametrize("bad", ["0069-11-30", "2026-13-01", "2079-12-31"])
def test_impossible_invoice_date_is_refused_before_any_write(kcy, bad):
    with pytest.raises(HqReceiveError) as ei:
        kcy.create(ALL_KCY, 16160.0, tax_inv_date=bad)
    assert ei.value.code == "bad_tax_inv_date"
    assert kcy.posted == [] and kcy.doctax.db_v2.list_tax_invoice_docs() == []


def test_retry_after_failed_parts9_post_saves_tax_once(kcy, monkeypatch):
    from src.hq_receive.writers import tax_invoice_pimas

    ok_post = tax_invoice_pimas.post_tax_invoice_jm0

    def failing_post(plan, *, operator):
        raise HqReceiveError("parts9_write_failed", "x")

    monkeypatch.setattr(tax_invoice_pimas, "post_tax_invoice_jm0", failing_post)
    with pytest.raises(HqReceiveError):
        kcy.create(ALL_KCY, 16160.0)
    assert kcy.doctax.db_v2.list_tax_invoice_docs() == []
    assert kcy.doctax.db_v2.list_tax_allocations() == []

    monkeypatch.setattr(tax_invoice_pimas, "post_tax_invoice_jm0", ok_post)
    assert kcy.create(ALL_KCY, 16160.0)["result"] == "saved"
    assert kcy.create(ALL_KCY, 16160.0)["result"] == "already_saved"
    assert len(kcy.posted) == 1 and len(kcy.doctax.db_v2.list_tax_invoice_docs()) == 1
    assert len(kcy.doctax.db_v2.list_tax_allocations()) == 2


def _open_ids(kcy):
    return [d["receipt_id"] for d in kcy.doctax.open_do_payload(vendor_acctno="7KCY")["do_receipts"]]


def _break_overlay(kcy, monkeypatch, step):
    """Supabase stops answering at ``step``, after PARTS9 has already committed."""
    real = getattr(kcy.doctax.db_v2, step)

    def down(*_a, **_kw):
        raise HqReceiveError("tax_overlay_failed", "down")

    monkeypatch.setattr(kcy.doctax.db_v2, step, down)
    return lambda: monkeypatch.setattr(kcy.doctax.db_v2, step, real)


@pytest.mark.parametrize("step", ["save_tax_invoice_doc", "save_follow_up", "save_tax_allocations"])
def test_parts9_only_save_is_reported_then_recovered_without_second_post(kcy, monkeypatch, step):
    save = lambda **kw: kcy.create(ALL_KCY, 16200.0, accept_variance=True, **kw)  # noqa: E731
    restore = _break_overlay(kcy, monkeypatch, step)
    with pytest.raises(HqReceiveError) as ei:
        save()
    assert ei.value.code == "tax_overlay_pending" and "KF26110029" in ei.value.message
    assert _open_ids(kcy) == ["r1", "r2"]

    restore()
    # Another number for any of these notes would claim the VAT twice, also for r2,
    # which PARTS9 only counts as "+1".
    for allocs, net in ((ALL_KCY, 16160.0), ([("r1", 10, 2), ("r1", 20, 1)], 3060.0), ([("r2", 10, 4)], 13100.0)):
        with pytest.raises(HqReceiveError) as ei:
            kcy.create(allocs, net, tax_inv_no="OTHER-1")
        assert ei.value.code == "tax_inv_unlinked"
        assert ei.value.extra["tax_inv_no"] == "KF26110029"
    assert len(kcy.posted) == 1

    # The operator may reopen from the other delivery note, so the order can change.
    out = save(receipt_ids=["r2", "r1"])
    assert out["result"] == "recovered" and out["parts9"]["status"] == "recovered"
    assert save()["result"] == "already_saved"
    assert len(kcy.posted) == 1 and _open_ids(kcy) == []
    v2 = kcy.doctax.db_v2
    assert len(v2.list_tax_invoice_docs()) == 1 and len(v2.list_tax_allocations()) == 2
    assert len(v2.list_follow_ups()) == 1


@pytest.mark.parametrize(
    "allocs, net, kw",
    [
        (ALL_KCY, 16160.5, {}),
        (ALL_KCY, 16160.0, {"tax_inv_date": "2026-11-29"}),
        ([("r2", 10, 4)], 13100.0, {}),
        ([("r1", 10, 2), ("r1", 20, 1), ("r2", 10, 3)], 16160.0, {"accept_variance": True}),
    ],
)
def test_recovery_refuses_when_request_is_not_the_posted_invoice(kcy, monkeypatch, allocs, net, kw):
    restore = _break_overlay(kcy, monkeypatch, "save_tax_invoice_doc")
    with pytest.raises(HqReceiveError):
        kcy.create(ALL_KCY, 16160.0)
    restore()
    with pytest.raises(HqReceiveError) as ei:
        kcy.create(allocs, net, **kw)
    assert ei.value.code == "tax_recover_mismatch"
    assert len(kcy.posted) == 1 and kcy.doctax.db_v2.list_tax_invoice_docs() == []


def test_match_half_stored_by_older_version_is_completed(kcy):
    """Before this fix one allocation could be stored and the next silently lost."""
    kcy.create(ALL_KCY, 16160.0)
    allocs = kcy.doctax.db_v2._MEMORY_TAX_ALLOC
    allocs[:] = [a for a in allocs if a["receipt_id"] == "r1"]
    with pytest.raises(HqReceiveError) as ei:
        kcy.create([("r2", 10, 4)], 13100.0, tax_inv_no="OTHER-1")
    assert ei.value.code == "tax_inv_unlinked"
    # After a reload only r2 is still offered; the full invoice total is typed again.
    out = kcy.create([("r2", 10, 4)], 16160.0)
    assert out["result"] == "recovered" and out["variance"] is False
    assert len(kcy.posted) == 1 and _open_ids(kcy) == []


def test_same_number_with_other_content_is_not_reported_as_saved(kcy):
    kcy.create([("r2", 10, 3)], 9825.0)
    with pytest.raises(HqReceiveError) as ei:
        kcy.create([("r2", 10, 1)], 3275.0)
    assert ei.value.code == "tax_doc_duplicate"
    assert len(kcy.posted) == 1


def test_supabase_down_refuses_before_parts9(kcy, monkeypatch):
    monkeypatch.setattr(
        kcy.doctax.db_v2, "get_hq_receive_settings",
        lambda: SimpleNamespace(write_enabled=True, hq_receive_require_supabase=False),
    )
    with pytest.raises(HqReceiveError) as ei:
        kcy.create(ALL_KCY, 16160.0)
    assert ei.value.code == "supabase_required" and kcy.posted == []


def test_overlay_errors_are_raised_not_kept_in_memory(kcy, monkeypatch):
    v2 = kcy.doctax.db_v2

    def broken_table(_client, _name):
        raise RuntimeError("connection reset")

    monkeypatch.setattr(v2, "_use_memory", lambda: False)
    monkeypatch.setattr(v2, "get_hq_receive_supabase_client", lambda: object())
    monkeypatch.setattr(v2, "_table", broken_table)
    for call in (
        lambda: v2.save_tax_invoice_doc({"tax_inv_no": "X"}),
        lambda: v2.save_tax_allocations([{"tax_doc_id": "t", "receipt_id": "r1"}]),
        lambda: v2.save_follow_up({"id": "f"}, strict=True),
        lambda: v2.list_vendor_tax_docs("7KCY"),
        lambda: v2.list_tax_allocations_checked("receipt_id", ["r1"]),
    ):
        with pytest.raises(HqReceiveError) as ei:
            call()
        assert ei.value.code == "tax_overlay_failed"
    assert not v2._MEMORY_TAX_DOCS and not v2._MEMORY_TAX_ALLOC and not v2._MEMORY_FOLLOWUPS


def test_held_line_is_not_matchable(kcy):
    kcy.receipts["r2"]["lines"][0]["status"] = "hold"
    with pytest.raises(HqReceiveError) as ei:
        kcy.create(ALL_KCY, 16160.0)
    assert ei.value.code == "tax_line"


def _post_with_fake_parts9(monkeypatch, vat_sources, jm0_rows=()):
    from src.hq_receive.writers import tax_invoice_pimas as w

    sql_log: list[tuple[str, dict]] = []

    class Conn:
        def execute(self, stmt, params=None):
            sql = str(stmt)
            sql_log.append((sql, params or {}))
            rows = [{"BILLNO": b} for b in vat_sources] if "BILLNO)) IN" in sql else []
            if "LIKE 'JM0 GR%'" in sql:
                rows = list(jm0_rows)
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows, first=lambda: None))

    class Engine:
        def begin(self):
            return contextlib.nullcontext(Conn())

    monkeypatch.setattr(w, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True))
    monkeypatch.setattr(w, "writer_engine_for_branch", lambda _b: Engine())
    monkeypatch.setattr(w, "_fetch_icmas_row", lambda _c, bcode: {"BCODE": bcode, "UI1": "ชิ้น"})
    monkeypatch.setattr(w, "stamp_icmas_isvat_after_tax_match", lambda *a, **k: True)
    plan = w.plan_tax_invoice_jm0(
        vendor_acctno="7KCY", vendor_name="KCY", tax_inv_no="KF26110029", tax_inv_date="2026-11-30",
        doc_base=15102.8, doc_vat=1057.2, doc_net=16160.0, source_gr_billno="GR26100351",
        source_gr_billnos=["GR26100351", "GR26100429"],
        lines=[{"bcode": "A1", "qty": 2, "price": 10, "amount": 20}],
    )
    return sql_log, lambda: w.post_tax_invoice_jm0(plan, operator="tester")


def test_writer_refuses_source_bill_that_already_claims_vat(monkeypatch):
    sql_log, post = _post_with_fake_parts9(monkeypatch, ["GR26100429"])
    with pytest.raises(HqReceiveError) as ei:
        post()
    assert ei.value.code == "source_has_vat" and "GR26100429" in ei.value.message
    assert not any("INSERT" in sql for sql, _ in sql_log)


def test_writer_posts_multi_gr_without_stock_or_ap(monkeypatch):
    sql_log, post = _post_with_fake_parts9(monkeypatch, [])
    assert post()["status"] == "posted"
    checked = next(p for sql, p in sql_log if "BILLNO)) IN" in sql)
    assert checked["bns"] == ["GR26100351", "GR26100429"]
    header_sql, header = next((s, p) for s, p in sql_log if "INSERT INTO dbo.PIMAS" in s)
    assert header["jourmode"] == "0" and header["aftertax"] == 16160.0
    assert header["remarks"] == "JM0 GR GR26100351 +1"
    assert "'Y', 'N', 0, 0, 0," in header_sql  # PAID=Y, DUEAMT=0
    assert not any("QTYOH2" in sql or "ICLOW" in sql for sql, _ in sql_log)


def _jm0_row(billno, po, remarks, bcode, qty):
    return {
        "BILLNO": billno, "BILLDATE": datetime(2026, 11, 30), "BEFORETAX": 100.0, "TAX": 7.0,
        "AFTERTAX": 107.0, "PO": po, "REMARKS": remarks, "BCODE": bcode, "QTY": qty,
    }


def test_writer_refuses_invoice_posted_by_someone_else_meanwhile(monkeypatch):
    rows = [_jm0_row("KF-OTHER", "GR26100429", "JM0 GR GR26100429", "Z9", 1.0)]
    sql_log, post = _post_with_fake_parts9(monkeypatch, [], rows)
    with pytest.raises(HqReceiveError) as ei:
        post()
    assert ei.value.code == "tax_inv_concurrent" and "KF-OTHER" in ei.value.message
    assert not any("INSERT" in sql for sql, _ in sql_log)


def test_jm0_lookup_keeps_only_invoices_that_may_cover_the_notes():
    from src.hq_receive.writers.tax_invoice_pimas import _vendor_jm0

    rows = [
        _jm0_row("SAME-NO", "GR9", "JM0 GR GR9", "Z9", 1.0),
        _jm0_row("FIRST-GR", "GR1", "JM0 GR GR1", "A1", 1.0),
        _jm0_row("FIRST-GR", "GR1", "JM0 GR GR1", "A1", 2.0),
        _jm0_row("COUNTED", "GR8", "JM0 GR GR8 +2", "A1", 1.0),
        _jm0_row("OTHER-ITEM", "GR8", "JM0 GR GR8 +2", "Z9", 1.0),
        _jm0_row("OTHER-GR", "GR7", "JM0 GR GR7", "A1", 1.0),
    ]
    conn = SimpleNamespace(
        execute=lambda *_a: SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))
    )
    found = _vendor_jm0(
        conn, vendor_acctno="7KCY", tax_inv_no="SAME-NO", gr_billnos=["GR1"], bcodes=["A1"]
    )
    assert {d["billno"]: d["more_grs"] for d in found} == {"SAME-NO": 0, "FIRST-GR": 0, "COUNTED": 2}
    assert found[1]["qty_by_bcode"] == {"A1": 3.0} and found[1]["tax_inv_date"] == "2026-11-30"


def test_ui_matches_many_delivery_notes():
    from src.hq_receive.ui import _HTML

    assert "wireTaxMatchPanel" in _HTML
    assert "accept_variance" in _HTML
    assert "receipt_ids: [rid]" not in _HTML


def test_docs_mention_gr_jm0_contract():
    from pathlib import Path

    doc = Path("/home/hqadmin/projects/kcw-api/docs/hq-receive-gr-jm0.md").read_text()
    assert "JOURMODE" in doc and "`2`" in doc
    assert "JOURMODE=0" in doc or "`0`" in doc
    assert "GRDS6912/149" in doc
