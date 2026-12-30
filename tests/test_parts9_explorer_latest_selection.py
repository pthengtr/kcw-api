"""ค้นหา PARTS9: the detail pane always belongs to the latest search / selection / branch.

Runs the real page script in node against a small DOM stub. ``fetch`` never answers on its own:
each scenario replies to the pending requests in whatever order it wants to prove.
"""

import json
import shutil
import subprocess

import pytest

from src.parts9_explorer.ui import page

OLD, NEW = "15050869", "12052378"

_HARNESS = r"""
const els = {}, dialogs = {}, alerts = [], timers = new Map(), requests = [];
let timerId = 0;
function mk(id) {
  return {
    id: id || "", value: "", textContent: "", innerHTML: "", className: "", hidden: false, checked: false,
    disabled: false, dataset: {}, style: {setProperty() {}}, options: [], selectedIndex: 0, offsetHeight: 0,
    listeners: {}, isConnected: true,
    classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
    fire(t, ev) { (this.listeners[t] || []).forEach(fn => fn(ev || {target: this})); },
    setAttribute() {}, getAttribute() { return null; }, removeAttribute() {},
    querySelector() { return mk(); }, querySelectorAll() { return []; }, closest() { return null; },
    appendChild(c) { this.options.push(c); }, append() {}, insertAdjacentHTML() {},
    remove() { this.isConnected = false; if (dialogs[this.id] === this) delete dialogs[this.id]; },
    focus() {}, scrollIntoView() {},
  };
}
const document = Object.assign(mk(), {
  documentElement: mk(),
  body: Object.assign(mk(), {appendChild(el) { dialogs[el.id] = el; }}),
  createElement: () => mk(),
  getElementById: (id) => /ProductDlg$/.test(id) ? (dialogs[id] || null) : (els[id] = els[id] || mk(id)),
});
const window = Object.assign(mk(), {matchMedia: () => ({matches: false})});
const localStorage = {getItem: () => null, setItem() {}};
const alert = (m) => { alerts.push(m); };
const confirm = () => true;
let typed = "";
const prompt = () => typed;
const setTimeout = (fn) => { timers.set(++timerId, fn); return timerId; };
const clearTimeout = (id) => { timers.delete(id); };
const runTimers = () => { const due = [...timers.values()]; timers.clear(); due.forEach(fn => fn()); };
const fetch = (url, opts) => new Promise((resolve, reject) => {
  requests.push({
    url, method: (opts && opts.method) || "GET", body: opts && opts.body ? JSON.parse(opts.body) : null,
    reply(data, status) { resolve({ok: !status || status < 400, status: status || 200, json: async () => data}); },
    fail() { reject(new Error("network")); },
  });
});
document.getElementById("site").value = "hq";
document.getElementById("site").options = [{text: "HQ"}, {text: "SYP"}];
"""

_HELPERS = r"""
const settle = async () => { for (let i = 0; i < 5; i++) await new Promise(r => setImmediate(r)); };
// Oldest unanswered request whose URL contains every given part.
function take(...parts) {
  const at = requests.findIndex(r => parts.every(p => (r.method + " " + r.url).includes(p)));
  if (at < 0) throw new Error("no pending request " + parts + " in " + requests.map(r => r.method + " " + r.url));
  return requests.splice(at, 1)[0];
}
const answer = async (req, data, status) => { req.reply(data, status); await settle(); };
const PRICE = {[OLD]: 111, [NEW]: 222, HQ: 0, SYP: 5000};
function row(bcode, site) {
  site = (site || "hq").toUpperCase();
  return {bcode, site, descr: "ชื่อ " + bcode, ui1: "ตัว", prices: {PRICE1: PRICE[bcode] + PRICE[site]},
    qtyoh2_hq: PRICE[bcode] + 1, qtyoh2_syp: PRICE[bcode] + 2, location_hq: "H" + bcode, location_syp: "S" + bcode};
}
function full(bcode, site) {
  site = site || "hq";
  return {
    product: Object.assign(row(bcode, site), {remarks_text: "โน้ต", extra_numbers: [], location1: site + "-" + bcode,
      qtymin: 3, qtyget: 4}),
    movement: {iclow: [{DOCNO: "PO-" + bcode + "-" + site}]}, fifo: null,
    insight: {status: "ready", site, bcode, summary: "insight-" + bcode + "-" + site, insight: {}, policy: {}},
  };
}
const type = (q) => { $("q").value = q; $("q").fire("input"); };
const search = (q) => { $("q").value = q; go(); };
const found = (bcode, site) => ({products: [row(bcode, site)]});
const isProduct = (bcode, site) => ["GET /parts9/api/product/" + bcode, "site=" + site];
const isSearch = (bcode, site) => ["/api/search?site=" + site, "&q=" + bcode];
const pickBranch = (site) => { $("site").value = site; $("site").fire("change"); };
const click = (sel, attrs) => document.fire("click", {target: {closest: (s) => s === sel
  ? {getAttribute: (k) => (attrs || {})[k]} : null}});
const tab = (name) => click("#histTabs [data-hist-tab]", {"data-hist-tab": name});
async function open(bcode, site) {
  search(bcode);
  await answer(take(...isSearch(bcode, site || "hq")), found(bcode, site));
  await answer(take(...isProduct(bcode, site || "hq")), full(bcode, site));
}
const state = () => ({
  code: (/<h2>(.*?)<\/h2>/.exec($("detail").innerHTML) || [])[1] || null,
  detail: $("detail").innerHTML, list: $("list").innerHTML, items: ITEMS.map(p => p.bcode),
  histCode: histBcode, histSite, hist: $("histBody").innerHTML, orderMsg: $("orderMsg").textContent,
  dialog: $("manageProductDlg") ? $("manageProductDlg").innerHTML : null,
  alerts, pending: requests.map(r => r.method + " " + r.url),
});
"""


def _run(scenario: str) -> dict:
    node = shutil.which("node")
    assert node, "node is required to run the explorer page script"
    html = page(
        user_name="t", site="hq", probes={"hq": {}, "syp": {}}, can_see_cost=True, can_delete_product=True
    )
    script = html[html.index("const $ = (id)") : html.rindex("</script>")]
    program = "\n".join(
        [
            _HARNESS,
            script,
            f"const OLD = {json.dumps(OLD)}, NEW = {json.dumps(NEW)};",
            _HELPERS,
            "(async () => {",
            scenario,
            "process.stdout.write(JSON.stringify(state()));",
            "})().catch(e => { console.error(e); process.exit(1); });",
        ]
    )
    done = subprocess.run([node, "-"], input=program, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _assert_shows(out: dict, code: str, other: str) -> None:
    """List, detail, price, stock and history panel all belong to ``code``."""
    price = {OLD: 111, NEW: 222}[code]
    assert out["code"] == code
    assert out["items"] == [code]
    assert out["histCode"] == code
    assert f"H{code}" in out["detail"] and f"S{code}" in out["detail"]
    assert str(price) in out["detail"] and str(price + 1) in out["detail"]
    for part in ("detail", "list", "hist"):
        assert other not in out[part]


def test_late_detail_of_previous_search_does_not_replace_latest():
    """The reported case: searched 12052378, detail showed 15050869."""
    out = _run(
        """
        search(OLD);
        await answer(take(...isSearch(OLD, "hq")), found(OLD));
        const late = take(...isProduct(OLD, "hq"));
        const lateInsight = take("/api/insight/" + OLD);
        await open(NEW);
        await answer(late, full(OLD));
        await answer(lateInsight, full(OLD).insight);
        if (histCache.insight.bcode !== NEW) throw new Error("insight of " + histCache.insight.bcode);
        $("manageProductBtn").onclick();
        await settle();
        """
    )
    _assert_shows(out, NEW, OLD)
    assert f"รหัส {NEW}" in out["dialog"]


def test_late_detail_is_dropped_while_new_search_is_still_loading():
    out = _run(
        """
        search(OLD);
        await answer(take(...isSearch(OLD, "hq")), found(OLD));
        search(NEW);
        await answer(take(...isProduct(OLD, "hq")), full(OLD));
        """
    )
    assert out["detail"] == ""
    assert "กำลังค้น" in out["list"]


@pytest.mark.parametrize("late", ["await answer(late, found(OLD));", "late.fail(); await settle();"])
def test_late_search_response_does_not_replace_latest(late):
    out = _run(
        f"""
        search(OLD);
        const late = take(...isSearch(OLD, "hq"));
        await open(NEW);
        {late}
        """
    )
    _assert_shows(out, NEW, OLD)


def test_enter_cancels_the_pending_typing_search():
    out = _run(
        """
        type(NEW);
        go();
        runTimers();
        """
    )
    assert len(out["pending"]) == 1


def test_late_detail_of_previous_row_in_same_list():
    out = _run(
        """
        search("1");
        await answer(take(...isSearch("1", "hq")), {products: [row(OLD), row(NEW)]});
        showP(1);
        await answer(take(...isProduct(NEW, "hq")), full(NEW));
        await answer(take(...isProduct(OLD, "hq")), full(OLD));
        """
    )
    assert out["code"] == out["histCode"] == NEW
    assert out["items"] == [OLD, NEW]


@pytest.mark.parametrize(("first", "last"), [("hq", "syp"), ("syp", "hq")])
def test_branch_switch_ignores_late_responses_of_other_branch(first, last):
    out = _run(
        f"""
        const first = "{first}", last = "{last}";
        $("site").value = first;
        search(NEW);
        await answer(take(...isSearch(NEW, first)), found(NEW, first));
        const lateDetail = take(...isProduct(NEW, first));
        go();
        const lateSearch = take(...isSearch(NEW, first));
        pickBranch(last);
        await answer(take(...isSearch(NEW, last)), found(NEW, last));
        await answer(take(...isProduct(NEW, last)), full(NEW, last));
        await answer(lateDetail, full(NEW, first));
        await answer(lateSearch, found(NEW, first));
        tab("order");
        $("editL").value = "9"; $("editGet").value = "";
        $("saveLQ").onclick();
        const save = take("POST", NEW + "/qtymin");
        if (save.body.site !== last) throw new Error("saved to " + save.body.site);
        """
    )
    price = {"hq": "222", "syp": "5,222"}
    assert out["code"] == NEW and out["histSite"] == last
    assert price[last] in out["detail"]
    if last == "hq":
        assert price["syp"] not in out["detail"]
    assert f"PO-{NEW}-{last}" in out["hist"]


def test_branch_switch_with_cleared_search_box_reloads_open_product():
    out = _run(
        """
        await open(NEW);
        $("q").value = "";
        pickBranch("syp");
        await answer(take(...isProduct(NEW, "syp")), full(NEW, "syp"));
        """
    )
    _assert_shows(out, NEW, OLD)
    assert out["histSite"] == "syp" and "5,222" in out["detail"]


@pytest.mark.parametrize(
    "reply",
    ["", "take(...isProduct(NEW, 'syp')).fail();", "take(...isProduct(NEW, 'syp')).reply({detail: 'SQL down'}, 500);"],
)
def test_branch_switch_with_cleared_search_box_never_offers_the_old_branch(reply):
    """While SYP is loading, or when it fails, no HQ panel is left that would save into HQ."""
    out = _run(
        f"""
        await open(NEW);
        tab("order");
        $("q").value = "";
        pickBranch("syp");
        {reply}
        await settle();
        """
    )
    assert "manageProductBtn" not in out["detail"] and "histBody" not in out["detail"]
    assert out["code"] is None and out["histCode"] == ""


def test_branch_switch_back_and_retry_after_failed_load():
    out = _run(
        """
        await open(NEW);
        $("q").value = "";
        pickBranch("syp");
        const late = take(...isProduct(NEW, "syp"));
        pickBranch("hq");
        await answer(late, full(NEW, "syp"));
        await answer(take(...isProduct(NEW, "hq")), full(NEW, "hq"));
        if (rowSite(ITEMS[0]) !== "hq") throw new Error("late SYP answer was used");
        pickBranch("syp");
        take(...isProduct(NEW, "syp")).fail();
        await settle();
        showP(0);
        await answer(take(...isProduct(NEW, "syp")), full(NEW, "syp"));
        tab("order");
        $("newWaitQty").value = "1";
        $("putWaiting").onclick();
        const save = take("POST", NEW + "/waiting");
        if (save.body.site !== "syp") throw new Error("saved to " + save.body.site);
        """
    )
    assert out["code"] == NEW and "บันทึกลงสาขา SYP" in out["hist"]


def test_order_panel_names_the_branch_it_saves_to_when_history_is_toggled():
    out = _run(
        """
        await open(NEW);
        click("#histSyp");
        tab("order");
        """
    )
    assert out["histSite"] == "syp" and "บันทึกลงสาขา HQ" in out["hist"]


@pytest.mark.parametrize(("name", "path"), [("sales", "/sales"), ("purchase", "/purchases")])
def test_late_history_of_previous_product_is_dropped(name, path):
    out = _run(
        f"""
        await open(OLD);
        tab("{name}");
        const late = take("/api/history/" + OLD + "{path}");
        await open(NEW);
        tab("{name}");
        await answer(take("/api/history/" + NEW + "{path}"), {{rows: [{{billno: "B-" + NEW}}]}});
        await answer(late, {{rows: [{{billno: "B-" + OLD}}]}});
        """
    )
    assert f"B-{NEW}" in out["hist"] and OLD not in out["hist"]


def test_history_branch_toggle_keeps_its_insight_after_refresh():
    """History toggled to SYP while the search branch is HQ: an HQ refresh must not fill it."""
    out = _run(
        """
        await open(NEW);
        click("#histSyp");
        await answer(take("/api/insight/" + NEW, "site=syp"), full(NEW, "syp").insight);
        refreshProductDetail(NEW, 0, {keepHist: true});
        await answer(take(...isProduct(NEW, "hq")), full(NEW));
        if (histCache.insight.site !== "syp") throw new Error("insight of " + histCache.insight.site);
        """
    )
    assert out["histSite"] == "syp"


def test_manage_dialog_never_opens_for_a_product_left_behind():
    out = _run(
        """
        search(OLD);
        await answer(take(...isSearch(OLD, "hq")), found(OLD));
        const detail = take(...isProduct(OLD, "hq"));
        $("manageProductBtn").onclick();
        const late = take(...isProduct(OLD, "hq"));
        await open(NEW);
        await answer(late, full(OLD));
        await answer(detail, full(OLD));
        """
    )
    _assert_shows(out, NEW, OLD)
    assert out["dialog"] is None and out["alerts"] == []


def test_manage_dialog_opens_when_clicked_before_detail_finished_loading():
    out = _run(
        """
        search(NEW);
        await answer(take(...isSearch(NEW, "hq")), found(NEW));
        $("manageProductBtn").onclick();
        await answer(take(...isProduct(NEW, "hq")), full(NEW));
        await answer(take(...isProduct(NEW, "hq")), full(NEW));
        """
    )
    assert out["code"] == NEW and f"รหัส {NEW}" in out["dialog"]


def test_new_search_closes_manage_dialog_of_previous_product():
    out = _run(
        """
        await open(OLD);
        $("manageProductBtn").onclick();
        await settle();
        if (!state().dialog) throw new Error("dialog did not open");
        search(NEW);
        """
    )
    assert out["dialog"] is None


@pytest.mark.parametrize("ok", [True, False])
def test_order_save_finishing_after_a_new_search(ok):
    reply = "{}" if ok else '{detail: "SQL down"}, 500'
    out = _run(
        f"""
        await open(OLD);
        tab("order");
        $("editL").value = "9"; $("editGet").value = "";
        $("saveLQ").onclick();
        const save = take("POST", OLD + "/qtymin");
        await open(NEW);
        $("orderMsg").textContent = "";
        await answer(save, {reply});
        """
    )
    _assert_shows(out, NEW, OLD)
    assert out["orderMsg"] == ""
    assert not [r for r in out["pending"] if f"/api/product/{OLD}" in r]
    # A failed save is still reported, with the code it belongs to.
    assert out["alerts"] == ([] if ok else [f"รหัส {OLD}: SQL down"])


def test_order_save_still_refreshes_the_open_product():
    out = _run(
        """
        await open(NEW);
        tab("order");
        $("editL").value = "9"; $("editGet").value = "";
        $("saveLQ").onclick();
        await answer(take("POST", NEW + "/qtymin"), {});
        const d = full(NEW);
        d.product.qtymin = 9;
        await answer(take(...isProduct(NEW, "hq")), d);
        if (ITEMS[0].qtymin !== 9) throw new Error("not refreshed");
        """
    )
    _assert_shows(out, NEW, OLD)
    assert "id='editL' type='number' min='0' step='any' value='9'" in out["hist"]


@pytest.mark.parametrize("moved", [True, False])
def test_delete_finishing_only_clears_its_own_product(moved):
    out = _run(
        f"""
        await open(OLD);
        $("manageProductBtn").onclick();
        await settle();
        typed = OLD;
        $("deleteProductBtn").onclick();
        await answer(take("/delete-check"), {{can_delete: true}});
        const del = take("DELETE", OLD);
        if ({json.dumps(moved)}) await open(NEW);
        await answer(del, {{}});
        """
    )
    assert out["alerts"] == [f"ลบรหัส {OLD} แล้ว"]
    if moved:
        _assert_shows(out, NEW, OLD)
    else:
        assert out["items"] == [] and "แล้ว" in out["detail"]


@pytest.mark.parametrize("mode", ["product", "code_size"])
def test_mode_change_drops_running_search(mode):
    out = _run(
        f"""
        search(OLD);
        const late = take(...isSearch(OLD, "hq"));
        $("q").value = "";
        setKind("{mode}");
        await answer(late, found(OLD));
        """
    )
    assert out["detail"] == "" and OLD not in out["list"]


def test_late_ap_detail_does_not_replace_product():
    out = _run(
        """
        setKind("ap");
        await answer(take("/api/ap/search"), {accounts: [{acctno: "CRRK", acctname: "x"}]});
        const late = take("/api/ap/CRRK");
        jumpProduct(NEW);
        await answer(take(...isSearch(NEW, "hq")), found(NEW));
        await answer(take(...isProduct(NEW, "hq")), full(NEW));
        await answer(late, {account: {acctno: "CRRK"}});
        """
    )
    _assert_shows(out, NEW, OLD)
