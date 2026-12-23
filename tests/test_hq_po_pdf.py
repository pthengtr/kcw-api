from src.hq_po.guards import HqPoError
from src.hq_po.pdf import (
    build_sheet_pdf,
    content_disposition,
    ensure_share_token,
    inline_remote_images,
    sheet_pdf_filename,
    stash_sheet_pdf,
    take_sheet_pdf,
    wrap_sheet_document,
)


def test_sheet_pdf_filename_uses_po_number():
    assert sheet_pdf_filename([{"docno": "HP6911-CD8B"}]) == "HP6911-CD8B.pdf"
    assert sheet_pdf_filename([{"docno": ""}, {"docno": "HP6910-A1B2"}]) == "HP6910-A1B2.pdf"
    assert sheet_pdf_filename([{"docno": "../evil name"}]) == "evil-name.pdf"
    assert sheet_pdf_filename([{"docno": ""}]) == "PO.pdf"


def test_content_disposition_inline_ascii():
    assert content_disposition("HP6911-CD8B.pdf") == 'inline; filename="HP6911-CD8B.pdf"'


def test_stash_sheet_pdf_roundtrip(monkeypatch):
    import hashlib

    store = {}

    def fake_hash(token):
        return hashlib.sha256((token or "").encode("utf-8")).hexdigest()

    def fake_save(client, *, doc_kind, site, filename, pdf, variant="simple", docno="", created_by=None, ttl_s=604800.0):
        import secrets
        from datetime import datetime, timezone, timedelta

        token = secrets.token_urlsafe(32)
        store[fake_hash(token)] = {
            "pdf": pdf,
            "filename": filename,
            "doc_kind": doc_kind,
            "site": site,
            "docno": docno,
            "variant": variant,
            "created_by": created_by,
            "expires_at": (datetime.now(timezone.utc) + timedelta(seconds=ttl_s)).isoformat(),
            "revoked_at": None,
        }
        return token, store[fake_hash(token)]["expires_at"]

    def fake_get(client, token):
        row = store.get(fake_hash((token or "").strip()))
        if not row or row.get("revoked_at"):
            return None
        from datetime import datetime, timezone

        if datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) <= datetime.now(timezone.utc):
            return None
        return row

    def fake_revoke(client, token):
        row = store.get(fake_hash((token or "").strip()))
        if not row:
            return False
        row["revoked_at"] = "2026-01-01T00:00:00+00:00"
        return True

    monkeypatch.setattr("src.hq_po.db.get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr("src.hq_po.db.save_share_link", fake_save)
    monkeypatch.setattr("src.hq_po.db.get_share_link", fake_get)
    monkeypatch.setattr(
        "src.hq_po.db.revoke_share_link",
        lambda client, token: fake_revoke(client, token),
    )

    token = stash_sheet_pdf(b"%PDF-1.4 x", "HP6911-CD8B.pdf")
    assert token
    assert take_sheet_pdf("missing") is None
    got = take_sheet_pdf(token)
    assert got == (b"%PDF-1.4 x", "HP6911-CD8B.pdf")
    # Multi-read within TTL — external browser / share may reload the URL.
    assert take_sheet_pdf(token) == got
    # Revoked rows stop serving.
    from src.hq_po.pdf import revoke_sheet_pdf

    assert revoke_sheet_pdf(token) is True
    assert take_sheet_pdf(token) is None


def test_wrap_sheet_document_is_printable_html():
    html = wrap_sheet_document('<article class="pos">ใบสั่งซื้อ</article>')
    assert "<!DOCTYPE html>" in html
    assert 'lang="th"' in html
    assert "ใบสั่งซื้อ" in html
    assert "Noto Sans Thai" in html
    # Remote webfonts stall headless Chrome and break mobile fetch.
    assert "fonts.googleapis.com" not in html


def test_inline_remote_images_embeds_ok_and_drops_missing(monkeypatch):
    from src.hq_po import pdf as pdf_mod

    def fake_data(url, *, timeout_s=2.5):
        if "ok.jpg" in url:
            return "data:image/jpeg;base64,qq=="
        return None

    monkeypatch.setattr(pdf_mod, "_data_uri_for", fake_data)
    html = (
        '<img class="pos-photo" src="https://cdn.example/ok.jpg" alt="">'
        '<img class="pos-photo" src="https://cdn.example/missing.jpg" alt="">'
        "<span>x</span>"
    )
    out = inline_remote_images(html)
    assert "data:image/jpeg;base64,qq==" in out
    assert "https://cdn.example/" not in out
    assert "missing.jpg" not in out
    assert "<span>x</span>" in out


def test_build_sheet_pdf_uses_selected_variant(monkeypatch):
    from src.hq_po import pdf as pdf_mod

    captured = {}

    monkeypatch.setattr(
        pdf_mod,
        "build_sheet_forms",
        lambda _groups: {
            "simple_html": "<div id='simple'>ย่อ</div>",
            "full_html": "<div id='full'>เต็ม</div>",
        },
    )

    def fake_html_to_pdf(html):
        captured["html"] = html
        return b"%PDF-1.4 fake"

    monkeypatch.setattr(pdf_mod, "html_to_pdf", fake_html_to_pdf)

    groups = [{"docno": "HP6911-CD8B", "vendor": "SM", "lines": [{"bcode": "1", "qty": 1}]}]
    pdf, name = build_sheet_pdf(groups, "simple")
    assert pdf.startswith(b"%PDF")
    assert name == "HP6911-CD8B.pdf"
    assert "ย่อ" in captured["html"]
    assert "เต็ม" not in captured["html"]

    pdf, name = build_sheet_pdf(groups, "full")
    assert name == "HP6911-CD8B.pdf"
    assert "เต็ม" in captured["html"]


def test_build_sheet_pdf_rejects_empty(monkeypatch):
    from src.hq_po import pdf as pdf_mod
    from src.hq_po.sheet import build_sheet_forms as real_build

    def boom(groups):
        raise HqPoError("empty", "ไม่มีรายการสำหรับใบสั่งซื้อ")

    monkeypatch.setattr(pdf_mod, "build_sheet_forms", boom)
    try:
        build_sheet_pdf([{"vendor": "V1", "lines": []}])
        assert False, "expected HqPoError"
    except HqPoError as exc:
        assert exc.code == "empty"
    monkeypatch.setattr(pdf_mod, "build_sheet_forms", real_build)


def test_html_to_pdf_with_chrome_when_available():
    from src.hq_po.pdf import _chrome_bin, html_to_pdf

    if not _chrome_bin():
        return
    pdf = html_to_pdf(
        wrap_sheet_document(
            "<style>@page{size:A4 portrait;margin:10mm}body{font-family:sans-serif}</style>"
            "<h1>ใบสั่งซื้อ HP6911-CD8B</h1><p>ทดสอบ</p>"
        )
    )
    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 500


def test_ensure_share_token_reuses_pdf_and_rotates_token(monkeypatch):
    """Saved POs must not re-render; only the capability token is rotated."""
    import hashlib
    from datetime import datetime, timedelta, timezone

    store: dict[str, dict] = {}
    builds = {"n": 0}

    def fake_hash(token):
        return hashlib.sha256((token or "").encode("utf-8")).hexdigest()

    def fake_save(client, *, doc_kind, site, filename, pdf, variant="simple", docno="", created_by=None, ttl_s=604800.0):
        import secrets
        import uuid

        token = secrets.token_urlsafe(32)
        link_id = str(uuid.uuid4())
        row = {
            "link_id": link_id,
            "token_hash": fake_hash(token),
            "pdf": pdf,
            "filename": filename,
            "doc_kind": doc_kind,
            "site": site,
            "docno": docno,
            "variant": variant,
            "created_by": created_by,
            "expires_at": (datetime.now(timezone.utc) + timedelta(seconds=ttl_s)).isoformat(),
            "revoked_at": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        store[link_id] = row
        return token, row["expires_at"]

    def fake_get(client, token):
        th = fake_hash((token or "").strip())
        for row in store.values():
            if row["token_hash"] != th or row.get("revoked_at"):
                continue
            if datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) <= datetime.now(timezone.utc):
                return None
            return {"pdf": row["pdf"], "filename": row["filename"]}
        return None

    def fake_find(client, *, doc_kind, site, docno, variant="simple"):
        key = (docno or "").strip()
        if not key:
            return None
        now = datetime.now(timezone.utc)
        matches = []
        for row in store.values():
            if row.get("revoked_at"):
                continue
            if row["doc_kind"] != doc_kind or row["site"] != site:
                continue
            if row["docno"] != key or row["variant"] != variant:
                continue
            if datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) <= now:
                continue
            matches.append(row)
        if not matches:
            return None
        matches.sort(key=lambda r: r["created_at"], reverse=True)
        return {
            "link_id": matches[0]["link_id"],
            "filename": matches[0]["filename"],
            "doc_kind": matches[0]["doc_kind"],
            "site": matches[0]["site"],
            "docno": matches[0]["docno"],
            "variant": matches[0]["variant"],
        }

    def fake_rotate(client, link_id, *, ttl_s=604800.0):
        import secrets

        row = store.get((link_id or "").strip())
        if not row:
            raise LookupError("share link not found")
        token = secrets.token_urlsafe(32)
        row["token_hash"] = fake_hash(token)
        row["expires_at"] = (datetime.now(timezone.utc) + timedelta(seconds=ttl_s)).isoformat()
        row["revoked_at"] = None
        return token, row["expires_at"]

    monkeypatch.setattr("src.hq_po.db.get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr("src.hq_po.db.save_share_link", fake_save)
    monkeypatch.setattr("src.hq_po.db.get_share_link", fake_get)
    monkeypatch.setattr("src.hq_po.db.find_active_share_link", fake_find)
    monkeypatch.setattr("src.hq_po.db.rotate_share_link_token", fake_rotate)

    sample = b"%PDF-1.4 reused"

    def build():
        builds["n"] += 1
        return sample, "HP6911-CD8B.pdf"

    token1, name1 = ensure_share_token(
        doc_kind="hq_po",
        site="HQ",
        variant="simple",
        docno="HP6911-CD8B",
        build=build,
    )
    assert builds["n"] == 1
    assert name1 == "HP6911-CD8B.pdf"
    assert take_sheet_pdf(token1) == (sample, "HP6911-CD8B.pdf")

    token2, name2 = ensure_share_token(
        doc_kind="hq_po",
        site="HQ",
        variant="simple",
        docno="HP6911-CD8B",
        build=build,
    )
    assert builds["n"] == 1, "must not regenerate Chrome PDF on reuse"
    assert name2 == "HP6911-CD8B.pdf"
    assert token2 != token1
    assert take_sheet_pdf(token1) is None
    assert take_sheet_pdf(token2) == (sample, "HP6911-CD8B.pdf")
    assert len(store) == 1, "must keep a single share_links row"


def test_ensure_share_token_draft_without_docno_always_builds(monkeypatch):
    builds = {"n": 0}

    monkeypatch.setattr("src.hq_po.db.get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(
        "src.hq_po.db.save_share_link",
        lambda client, **kwargs: (__import__("secrets").token_urlsafe(8), "2099-01-01T00:00:00+00:00"),
    )
    monkeypatch.setattr(
        "src.hq_po.db.find_active_share_link",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("find must not run without docno")),
    )

    def build():
        builds["n"] += 1
        return b"%PDF-1.4 draft", "PO.pdf"

    ensure_share_token(
        doc_kind="hq_po",
        site="HQ",
        variant="simple",
        docno="",
        build=build,
    )
    ensure_share_token(
        doc_kind="hq_po",
        site="HQ",
        variant="simple",
        docno="",
        build=build,
    )
    assert builds["n"] == 2


def test_share_link_bytea_hex_roundtrip_and_legacy_decode():
    import base64
    from types import SimpleNamespace

    from src.hq_po.db import _decode_share_pdf_bytes, get_share_link, save_share_link

    sample_pdf = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
    stored_rows: dict[str, dict] = {}

    class FakeQuery:
        def __init__(self):
            self._action = None
            self._payload = None
            self._eq_hash = None

        def insert(self, row):
            self._action = "insert"
            self._payload = dict(row)
            return self

        def select(self, _cols):
            self._action = "select"
            return self

        def eq(self, col, val):
            if col == "token_hash":
                self._eq_hash = val
            return self

        def limit(self, _n):
            return self

        def execute(self):
            if self._action == "insert":
                # Simulate Postgres bytea: \x<hex> stores raw bytes and returns \x<hex>.
                raw = self._payload["pdf_bytes"]
                assert raw.startswith("\\x"), f"expected Postgres bytea hex, got {raw[:16]!r}"
                raw_bytes = bytes.fromhex(raw[2:])
                self._payload["pdf_bytes"] = "\\x" + raw_bytes.hex()
                stored_rows[self._payload["token_hash"]] = self._payload
                return SimpleNamespace(data=[self._payload])
            if self._action == "select":
                row = stored_rows.get(self._eq_hash)
                return SimpleNamespace(data=[dict(row)] if row else [])
            return SimpleNamespace(data=[])

    class FakeClient:
        def schema(self, _name):
            return self

        def from_(self, _table):
            return FakeQuery()

    client = FakeClient()
    token, _expires = save_share_link(
        client,
        doc_kind="hq_po",
        site="HQ",
        filename="HP6912-B083.pdf",
        pdf=sample_pdf,
    )
    row = get_share_link(client, token)
    assert row is not None
    assert row["pdf"] == sample_pdf

    # Legacy rows saved plain base64 into bytea, so Postgres returned \x + hex(ascii_base64).
    legacy_b64_bytes = base64.b64encode(sample_pdf)
    legacy_postgrest_hex = "\\x" + legacy_b64_bytes.hex()
    assert _decode_share_pdf_bytes(legacy_postgrest_hex) == sample_pdf

    # Plain base64 or raw bytes still decode cleanly.
    assert _decode_share_pdf_bytes(legacy_b64_bytes.decode("ascii")) == sample_pdf
    assert _decode_share_pdf_bytes(sample_pdf) == sample_pdf


def test_find_original_share_link_keeps_expired_snapshot():
    from types import SimpleNamespace

    from src.hq_po.db import find_original_share_link

    sample_pdf = b"%PDF-1.4 original"
    rows = [
        {
            "link_id": "old",
            "doc_kind": "hq_po",
            "site": "HQ",
            "filename": "HP6912-6355.pdf",
            "pdf_bytes": "\\x" + sample_pdf.hex(),
            "content_type": "application/pdf",
            "variant": "simple",
            "docno": "HP6912-6355",
            "expires_at": "2026-12-01T00:00:00+00:00",
            "revoked_at": None,
            "created_at": "2026-12-18T02:09:45+00:00",
        },
        {
            "link_id": "later",
            "doc_kind": "hq_po",
            "site": "HQ",
            "filename": "HP6912-6355.pdf",
            "pdf_bytes": "\\x" + b"%PDF-1.4 later".hex(),
            "content_type": "application/pdf",
            "variant": "simple",
            "docno": "HP6912-6355",
            "expires_at": "2026-12-30T00:00:00+00:00",
            "revoked_at": None,
            "created_at": "2026-12-23T00:00:00+00:00",
        },
    ]

    class FakeQuery:
        def select(self, _cols):
            return self

        def eq(self, _col, _val):
            return self

        def order(self, _col, desc=False):
            return self

        def limit(self, _n):
            return self

        def execute(self):
            return SimpleNamespace(data=list(rows))

    class FakeClient:
        def schema(self, _name):
            return self

        def from_(self, _table):
            return FakeQuery()

    found = find_original_share_link(
        FakeClient(),
        doc_kind="hq_po",
        site="HQ",
        docno="HP6912-6355",
        variant="simple",
    )
    assert found is not None
    assert found["link_id"] == "old"
    assert found["pdf"] == sample_pdf

