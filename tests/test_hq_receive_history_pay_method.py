"""History list shows each bill's pay method from the overlay row."""

from __future__ import annotations

import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from app.routers import hq_receive as router
from src.hq_receive import db
from src.hq_receive.ui import page


class _Query:
    """PostgREST stand-in that returns only the selected columns."""

    def __init__(self, store):
        self.store = store
        self.cols: list[str] = []
        self.window = (0, 0)

    def select(self, cols, **_kw):
        self.cols = cols.split(",")
        return self

    def order(self, *_a, **_kw):
        return self

    def or_(self, _filters):
        return self

    def range(self, start, end):
        self.window = (start, end)
        return self

    def execute(self):
        start, end = self.window
        self.store.calls += 1
        rows = [{c: r.get(c) for c in self.cols} for r in self.store.rows[start : end + 1]]
        return SimpleNamespace(data=rows, count=len(self.store.rows))


@pytest.fixture
def store(monkeypatch):
    store = SimpleNamespace(calls=0, rows=[
        {"receipt_id": "r1", "status": "confirmed", "vendor_billno": "SR69120734",
         "kcw_billno": "KBN691200978", "vendor_acctno": "7ทย", "net": 6920.0,
         "receive_date": "2026-12-30", "pay_method": "credit"},
        {"receipt_id": "r2", "status": "confirmed", "pay_method": "cash"},
        {"receipt_id": "r3", "status": "draft", "pay_method": None},
    ])

    def table(_client, name):
        assert name == "receipts"
        return _Query(store)

    monkeypatch.setattr(db, "_use_memory", lambda: False)
    monkeypatch.setattr(db, "get_hq_receive_supabase_client", lambda: object())
    monkeypatch.setattr(db, "_table", table)
    monkeypatch.setattr(router, "_require_api", lambda _req: ({"name": "t"}, None))
    return store


def test_history_api_returns_pay_method_in_one_query(store):
    out = router.api_history(None, page=1, page_size=30)
    assert [r["pay_method"] for r in out["receipts"]] == ["credit", "cash", None]
    assert out["total"] == 3 and store.calls == 1


def test_history_api_keeps_paging_and_shows_edited_value(store):
    store.rows[0].update(pay_method="cash", receive_date="2026-12-31")
    out = router.api_history(None, page=1, page_size=2, q="SR69120734")
    assert out["receipts"][0]["pay_method"] == "cash"
    assert out["receipts"][0]["receive_date"] == "2026-12-31"
    assert out["receipts"][0]["status"] == "confirmed"
    second = router.api_history(None, page=2, page_size=2)
    assert [r["receipt_id"] for r in second["receipts"]] == ["r3"]


def test_history_table_has_separate_pay_method_column():
    html = page()
    head = html.split('<table id="historyTable">', 1)[1].split("</thead>", 1)[0]
    assert '<th class="hist-pay">วิธีชำระ</th>' in head
    assert 'data-sort="status">สถานะ' in head
    assert '<td class="hist-pay">${histPayMethodHtml(r)}</td>' in html


def test_history_pay_method_labels():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    html = page()
    fn = "function histPayMethodHtml" + html.split("function histPayMethodHtml", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
    rows = [{"pay_method": v} for v in ("credit", "cash", "", None, "transfer", "toString")] + [{}]
    program = fn + f"console.log(JSON.stringify({json.dumps(rows)}.map(histPayMethodHtml)));"
    done = subprocess.run([node, "-"], input=program, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert "pay-credit" in out[0] and "ลงบัญชี" in out[0]
    assert "pay-cash" in out[1] and "ชำระสด" in out[1]
    assert all(o.endswith(">—</span>") for o in out[2:])
