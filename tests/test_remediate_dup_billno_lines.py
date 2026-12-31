"""Overlay line repair keeps a colliding bill's own products and drops the other creditor."""

from __future__ import annotations

from scripts.remediate_hq_receive_dup_billno_lines import plan_line_repair


BM_0130 = [
    {"line_no": 10, "bcode": "12050504", "qty": 2, "amount": 600},
    {"line_no": 20, "bcode": "12050126", "qty": 200, "amount": 2000},
    {"line_no": 30, "bcode": "12050505", "qty": 1, "amount": 1100},
]
KTC_0130 = [
    {"line_no": 10, "bcode": "12053432", "qty": 2, "amount": 7000},
    {"line_no": 20, "bcode": "30050802", "qty": 2, "amount": 1300},
]
MIXED_0130 = [
    {"line_no": 10, "bcode": "12053432", "qty": 2, "amount": 7000},
    {"line_no": 20, "bcode": "12050504", "qty": 2, "amount": 600},
    {"line_no": 30, "bcode": "30050802", "qty": 2, "amount": 1300},
    {"line_no": 40, "bcode": "12050126", "qty": 200, "amount": 2000},
    {"line_no": 50, "bcode": "12050505", "qty": 1, "amount": 1100},
]


def test_mixed_overlay_plans_only_the_other_creditor_lines():
    plan = plan_line_repair(overlay_lines=MIXED_0130, own_lines=BM_0130, other_lines=KTC_0130)
    assert plan is not None
    assert plan["foreign_bcodes"] == ["12053432", "30050802"]
    assert plan["keep_bcodes"] == ["12050126", "12050504", "12050505"]
    assert [ln["bcode"] for ln in plan["after"]] == ["12050504", "12050126", "12050505"]


def test_clean_overlay_is_left_alone():
    assert plan_line_repair(overlay_lines=BM_0130, own_lines=BM_0130, other_lines=KTC_0130) is None


def test_missing_own_product_is_not_rewritten():
    partial = [ln for ln in MIXED_0130 if ln["bcode"] != "12050505"]
    assert plan_line_repair(overlay_lines=partial, own_lines=BM_0130, other_lines=KTC_0130) is None
