"""ค้นหา PARTS9: column / pane layout of the product list, remembered per user."""

import pytest

from src.parts9_explorer.ui import page
from tests.test_parts9_explorer_latest_selection import _run

# Real pane size, and a store that survives loadLayout().
_SETUP = """
const store = {};
localStorage.setItem = (k, v) => { store[k] = v; };
localStorage.getItem = (k) => (k in store ? store[k] : null);
globalThis.getComputedStyle = () => ({paddingLeft: "11px", paddingRight: "11px"});
$("list").clientWidth = 940;
const check = (ok, why) => { if (!ok) throw new Error(why); };
const total = (px) => Object.values(px).reduce((a, b) => a + b, 0);
const pick = (col, checked) => $("colMenu").fire("change", {target: {dataset: {col}, checked}});
"""


def test_hidden_column_gives_its_width_to_the_rest_and_is_remembered():
    out = _run(
        _SETUP
        + """
        const before = fitCols(918);
        pick("qty_syp", false);
        const after = fitCols(918);
        check(!("qty_syp" in after), "still laid out");
        check(Object.keys(after).every(k => after[k] > before[k]), "not expanded");
        check(Math.abs(total(after) - 918) < 0.01, "not the pane width");
        layout = loadLayout();
        check(!colOn("qty_syp") && colOn("qty_hq"), "not remembered");
        pick("qty_syp", true);
        check(loadLayout().hidden.length === 0, "not shown again");
        pick("qty_syp", false);
        await open(NEW);
        """
    )
    cards = out["list"].split("results-cards")[1]
    assert "<span class='lbl'>HQ</span>" in cards
    assert "<span class='lbl'>SYP</span>" not in cards
    # Hiding is about the list only: the detail pane still shows both branches.
    assert "S12052378" in out["detail"]


@pytest.mark.parametrize("room", [702, 760, 853, 918, 1050])
def test_columns_always_fill_the_pane_and_keep_their_minimum(room):
    _run(
        _SETUP
        + f"""
        layout.w = {{descr: 2000, model: 1}};
        const px = fitCols({room});
        check(Math.abs(total(px) - {room}) < 0.01, "sum " + total(px));
        COLS.forEach(c => check(px[c.k] >= c.min - 0.01, c.k + " " + px[c.k]));
        """
    )


def test_dragging_a_column_line_only_moves_width_between_its_neighbours():
    _run(
        _SETUP
        + """
        const grip = mk();
        grip.dataset.grip = "model";
        grip.setPointerCapture = () => {};
        grip.removeEventListener = () => {};
        const before = fitCols(918);
        startColDrag({clientX: 100, pointerId: 1, preventDefault() {}}, grip);
        grip.fire("pointermove", {clientX: 140});
        let now = fitCols(918);
        check(Math.abs(now.descr - before.descr - 40) < 0.01 && Math.abs(before.model - now.model - 40) < 0.01, "moved");
        check(Math.abs(now.pcode - before.pcode) < 0.01, "other column moved");
        grip.fire("pointermove", {clientX: 5000});
        now = fitCols(918);
        check(Math.abs(now.model - 62) < 0.01 && Math.abs(total(now) - 918) < 0.01, "past the minimum");
        grip.fire("lostpointercapture");
        check(Math.abs(loadLayout().w.descr - layout.w.descr) < 0.01, "not saved");
        """
    )


def test_resizing_does_not_sort():
    out = _run(
        """
        await open(NEW);
        const th = {dataset: {sort: "model"}};
        $("list").fire("click", {target: {closest: (s) => s === ".col-grip" || s === "th[data-sort]" ? th : null}});
        if ($("sort").value) throw new Error("sorted " + $("sort").value);
        $("list").fire("click", {target: {closest: (s) => s === "th[data-sort]" ? th : null}});
        if ($("sort").value !== "model") throw new Error("header click no longer sorts");
        """
    )
    assert len([r for r in out["pending"] if "sort=model" in r]) == 1


@pytest.mark.parametrize(
    "saved", ["not json", "null", '{"split": 500, "hidden": "x", "w": {"descr": -5}}', '{"hidden": ["bcode", "nope"]}']
)
def test_unusable_saved_layout_falls_back_to_default(saved):
    _run(
        _SETUP
        + f"""
        store[LAYOUT_KEY] = {saved!r};
        layout = loadLayout();
        check(layout.split === 70 && !layout.hidden.length && !Object.keys(layout.w).length, JSON.stringify(layout));
        """
    )


def test_layout_is_stored_per_user_without_exposing_the_line_id():
    def key(user: str) -> str:
        html = page(user_name="t", site="hq", probes={}, user_key=user)
        assert user not in html
        return html.split('const LAYOUT_KEY = "kcw.parts9.layout.v1:" + ')[1].split(";")[0]

    assert key("Uaaa111") == key("Uaaa111") != key("Ubbb222")
