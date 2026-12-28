"""Guards of the approved-list ICMAS.VENDOR backfill."""

import pytest

from scripts import remediate_hq_receive_product_vendor as fix

ITEM = {"bcode": "P1", "billno": "INV1", "old_vendor": "OLD", "new_vendor": "NEW"}
READY = {"vendor": "OLD", "latest_billno": "INV1", "bill_accts": ["NEW"], "new_vendor_active": True}


@pytest.mark.parametrize(
    "live, reason",
    [
        ({}, ""),
        ({"vendor": None}, "missing_icmas"),
        ({"vendor": "NEW"}, "already_ok"),
        ({"vendor": "THIRD"}, "vendor_is_now_THIRD"),
        ({"latest_billno": "INV2"}, "newer_bill_INV2"),
        ({"latest_billno": None}, "newer_bill_none"),
        ({"bill_accts": ["OLD"]}, "bill_creditor_is_OLD"),
        ({"bill_accts": ["NEW", "OLD"]}, "bill_creditor_is_NEW/OLD"),
        ({"bill_accts": []}, "bill_creditor_is_missing"),
        ({"new_vendor_active": False}, "new_vendor_inactive"),
    ],
)
def test_skip_reason(live, reason):
    assert fix.skip_reason(ITEM, {**READY, **live}) == reason


class _Engine:
    def begin(self):
        return self

    def __enter__(self):
        return "conn"

    def __exit__(self, *_exc):
        return False


def test_apply_writes_only_items_that_still_pass(monkeypatch):
    drifted = {**ITEM, "bcode": "P2"}
    monkeypatch.setattr(
        fix, "read_live", lambda _c, i: READY if i["bcode"] == "P1" else {**READY, "vendor": "THIRD"}
    )
    moved = []

    def move(_conn, **kw):
        moved.append(kw)
        return {"old_vendor": "OLD", "new_vendor": "NEW", "waiting_rows": 2}

    monkeypatch.setattr(fix, "_move_product_vendor", move)
    out = fix.apply_items(_Engine(), [ITEM, drifted])
    assert [(r["bcode"], r["status"], r["waiting_rows"]) for r in out] == [
        ("P1", "updated", 2),
        ("P2", "vendor_is_now_THIRD", 0),
    ]
    assert moved == [{"bcode": "P1", "billno": "INV1", "old_acct": "OLD", "new_acct": "NEW"}]


def test_items_file_rejects_blank_and_duplicate(tmp_path):
    path = tmp_path / "items.csv"
    head = "bcode,billno,old_vendor,new_vendor\n"
    path.write_text(head + "P1,INV1,OLD,\n")
    with pytest.raises(SystemExit):
        fix.load_items(path)
    path.write_text(head + "P1,INV1,OLD,NEW\nP1,INV1,OLD,NEW\n")
    with pytest.raises(SystemExit):
        fix.load_items(path)
