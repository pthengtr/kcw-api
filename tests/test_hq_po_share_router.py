from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.hq_po_share import router


def _app(monkeypatch, rows):
    monkeypatch.setattr("app.routers.hq_po_share.get_hq_po_supabase_client", lambda: object())

    def fake_get(client, token):
        return rows.get((token or "").strip())

    monkeypatch.setattr("app.routers.hq_po_share.get_share_link", fake_get)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


ROW = {
    "pdf": b"%PDF-1.4 fake",
    "filename": "HP6911-CD8B.pdf",
    "content_type": "application/pdf",
    "doc_kind": "hq_po",
}


def test_share_hq_po_streams_pdf(monkeypatch):
    client = _app(monkeypatch, {"tok1": ROW})
    res = client.get("/share/hq-po/tok1")
    assert res.status_code == 200
    assert res.content == b"%PDF-1.4 fake"
    assert res.headers["Content-Disposition"] == 'inline; filename="HP6911-CD8B.pdf"'
    assert res.headers["Cache-Control"] == "no-store"
    assert res.headers["X-Robots-Tag"] == "noindex"


def test_share_syp_po_streams_pdf(monkeypatch):
    client = _app(monkeypatch, {"tok2": {**ROW, "filename": "SP6911-ABCD.pdf"}})
    res = client.get("/share/syp-po/tok2")
    assert res.status_code == 200
    assert res.content == b"%PDF-1.4 fake"


def test_share_unknown_token_404(monkeypatch):
    client = _app(monkeypatch, {})
    res = client.get("/share/hq-po/missing")
    assert res.status_code == 404
