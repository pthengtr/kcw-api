import pytest
from datetime import date

from src.handlers.explorer_entry import is_explorer_command
from src.parts9_explorer.cost_access import (
    can_delete_explorer_product,
    can_see_explorer_cost,
    redact_insight,
    redact_movement,
    redact_trade_history,
)
from src.parts9_explorer.fifo import (
    annotate_yearly,
    attach_line_costs,
    build_benchmarks,
    build_yearly,
    insight_avg_buy,
    last_calendar_years,
)
from src.parts9_explorer.net import is_tailscale_cg_nat
from src.parts9_explorer.query import (
    format_size_line,
    infer_doc_kind,
    maybe_document_query,
    parse_query,
    size_labels,
)
from src.parts9_explorer.search import (
    _DOC_SPECS,
    _pack_doc,
    existing_product_image_urls,
    product_image_urls,
    product_thumb_url,
)
from src.parts9_explorer.config import get_explorer_settings
from src.parts9_explorer.ui import page


def test_parse_code_size_query():
    from src.parts9_explorer.query import code_size_query_valid, parse_code_size_query, parse_query

    seal = parse_code_size_query("ซีล 31×46×7")
    assert seal.code1 == "C"
    assert seal.size1 == "31"
    assert seal.size2 == "46"
    assert seal.size3 == "7"
    assert code_size_query_valid(seal)

    bearing = parse_code_size_query("I นอก 72 หนา 17")
    assert bearing.code1 == "I"
    assert bearing.size2 == "72"
    assert bearing.size3 == "17"
    assert code_size_query_valid(bearing)

    cvjoint = parse_code_size_query("G ปลอก 1 ยาว 24")
    assert cvjoint.code1 == "G"
    assert cvjoint.size1 == "1"
    assert cvjoint.size2 == "24"
    assert cvjoint.size3 is None
    assert code_size_query_valid(cvjoint)

    hose = parse_code_size_query("L หัวสาย 1 NN12 หัวสาย 2 NS17 ยาว 24")
    assert hose.code1 == "L"
    assert hose.size1 == "NN12"
    assert hose.size2 == "NS17"
    assert hose.size3 == "24"
    assert code_size_query_valid(hose)

    oring = parse_code_size_query("O ใน 35 หนา 3")
    assert oring.code1 == "O"
    assert oring.size1 == "35"
    assert oring.size2 == "3"
    assert oring.size3 is None

    prefixed = parse_query("รหัสขนาด C 31 46 7")
    assert prefixed.search_mode == "code_size"
    assert prefixed.code1 == "C"

    assert not code_size_query_valid(parse_code_size_query("ซีล"))


def test_explorer_page_has_code_size_mode():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})
    assert 'data-k="code_size"' in html
    assert "รหัส+ขนาด" in html


def test_explorer_page_has_code_size_panel():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})
    assert 'id="codeSizePanel"' in html
    assert 'id="code1"' in html
    assert 'id="sizeFields"' in html
    assert 'id="searchBtn"' in html
    assert 'class="search-form"' in html
    assert 'class="search-actions"' in html
    assert "code-size-fields" in html
    assert "buildCodeSizeQuery" in html
    assert "mode-code-size" in html
    assert "resetCodeSizeForm" in html
    assert "--field-h" in html
    assert ">HQ</option>" in html
    assert ">SYP</option>" in html
    assert 'id="searchPanel"' in html
    assert 'id="searchToggle"' in html
    assert "collapseSearchPanelIfMobile" in html
    assert "Live typing must not auto-hide the mobile search panel." in html
    assert "go(null, { collapse: false })" in html
    assert "opts && opts.collapse" in html
    assert '"C": ["ใน", "นอก", "หนา"]' in html
    assert '"C": "ซีล"' in html
    assert "กรอกบางช่องก็ค้นได้" in html


def test_format_size_line_by_code1():
    assert format_size_line("C", "31", "46", "7", compact=True) == "ใน 31 / นอก 46 / หนา 7"
    assert format_size_line("O", "35", "3", None, compact=True) == "ใน 35 / หนา 3"
    assert format_size_line("I", None, "72", "17", compact=True) == "นอก 72 / หนา 17"
    assert format_size_line("C", "", "", "") == ""
    assert "ขนาด:" in format_size_line("C", "31", "46", "7")
    assert size_labels("Q") == ("เตเปอร์", "แกนโต", None)


def test_size_labels_match_icmas_dictionary():
    """SIZE_LABELS A–P must match kcw-docs ICMAS dictionary §7."""
    from src.parts9_explorer.query import CODE1_LABELS, SIZE_LABELS

    dictionary = {
        "A": ("สูง", "กว้าง", None),
        "C": ("ใน", "นอก", "หนา"),
        "D": ("ใน", "นอก", "หนา"),
        "E": ("ใน", "นอก", "หนา"),
        "F": ("ใน", "นอก", "สูง"),
        "G": ("ปลอก", "ยาว", None),
        "I": ("ใน", "นอก", "หนา"),
        "K": ("ยาว(นิ้ว)", "ฟัน", "ขนาดรูเฟือง"),
        "L": ("หัวสาย 1", "หัวสาย 2", "ยาว"),
        "O": ("ใน", "หนา", None),
        "P": ("ใน", "นอก", "สูง"),
    }
    for code, expected in dictionary.items():
        assert code in CODE1_LABELS
        assert SIZE_LABELS[code] == expected


def test_code_size_ui_queries_for_all_dictionary_codes():
    from src.parts9_explorer.query import SIZE_LABELS, code_size_query_valid, parse_code_size_query

    samples = {
        "A": ("10", "20", None),
        "C": ("31", "46", "7"),
        "D": ("20", "30", "5"),
        "E": ("15", "25", "3"),
        "F": ("100", "200", "50"),
        "G": ("1", "24", None),
        "I": ("20", "47", "14"),
        "K": ("10", "22", "100"),
        "L": ("NN12", "NS17", '24"'),
        "O": ("35", "3", None),
        "P": ("50", "60", "80"),
    }
    for code, (v1, v2, v3) in samples.items():
        labels = SIZE_LABELS[code]
        parts = [code]
        for idx, lbl in enumerate(labels):
            val = (v1, v2, v3)[idx]
            if lbl and val is not None:
                parts.extend([lbl, str(val)])
        parsed = parse_code_size_query(" ".join(parts))
        assert parsed.code1 == code
        assert parsed.size1 == v1
        assert parsed.size2 == v2
        assert parsed.size3 == v3
        assert code_size_query_valid(parsed)


def test_explorer_commands():
    assert is_explorer_command("parts9")
    assert is_explorer_command("ค้นหา")
    assert is_explorer_command("สำรวจ")
    assert not is_explorer_command("สินค้า 22010585")
    assert not is_explorer_command("เช็คสต็อก")


def test_tailscale_cgnat():
    assert is_tailscale_cg_nat("100.113.143.97")
    assert is_tailscale_cg_nat("100.64.0.1")
    assert is_tailscale_cg_nat("100.127.255.1")
    assert not is_tailscale_cg_nat("192.168.1.21")
    assert not is_tailscale_cg_nat("100.63.0.1")
    assert not is_tailscale_cg_nat("127.0.0.1")
    assert is_tailscale_cg_nat("fd7a:115c:a1e0::7b3a:8f62")


def test_parse_bcode_and_seal_sizes():
    p = parse_query("22010585")
    assert p.kind == "product"
    assert p.bcode_prefix == "22010585"
    s = parse_query("ซีล 31 46 7")
    assert s.code1 == "C"
    assert s.sizes == ["31", "46", "7"]
    d = parse_query("KCPN6901-12")
    assert d.kind == "document"
    assert d.docno.startswith("KCPN")
    assert d.doc_kind == "pv"
    po = parse_query("PO6905-392")
    assert po.doc_kind == "po"
    assert po.want_product is False
    pi = parse_query("pi 254929")
    assert pi.doc_kind == "pi"
    assert pi.docno == "254929"
    thai = parse_query("ค้างรับ PO6905-392")
    assert thai.doc_kind == "iclow"
    assert infer_doc_kind("8K69-0013225") == "si"
    assert infer_doc_kind("RC6907-001") == "rv"
    note = parse_query("โน้ต 103772300")
    assert note.doc_kind == "pv"
    assert note.docno == "103772300"
    assert parse_query("note BA25656").doc_kind == "pv"
    assert maybe_document_query("103772300")
    assert maybe_document_query("PACO4-260700251")
    assert not maybe_document_query("ซีล 31 46")


def test_product_image_urls(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    get_explorer_settings.cache_clear()
    urls = product_image_urls("ABC")
    assert urls[0].endswith("/pictures/product/ABC/ABC.jpg")
    assert product_thumb_url("ABC") == urls[0]
    assert product_thumb_url("") == ""
    get_explorer_settings.cache_clear()


def test_product_image_urls_falls_back_to_https_db_url(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.setenv("SUPABASE_DB_URL", "https://from-db-url.supabase.co")
    get_explorer_settings.cache_clear()
    urls = product_image_urls("XYZ")
    assert urls[0].startswith("https://from-db-url.supabase.co/storage/")
    get_explorer_settings.cache_clear()


def test_existing_product_image_urls_lists_then_falls_back(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    get_explorer_settings.cache_clear()

    def _boom(_bcode):
        raise RuntimeError("storage down")

    monkeypatch.setattr(
        "src.handlers.image._list_expected_image_items",
        _boom,
        raising=False,
    )
    # Import path used inside existing_product_image_urls
    import src.handlers.image as image_mod

    monkeypatch.setattr(image_mod, "_list_expected_image_items", _boom)
    urls = existing_product_image_urls("ABC")
    assert len(urls) == 5
    assert urls[0].endswith("/ABC/ABC.jpg")

    monkeypatch.setattr(
        image_mod,
        "_list_expected_image_items",
        lambda bcode: [
            {
                "path": f"product/{bcode}/{bcode}.jpg",
                "name": f"{bcode}.jpg",
                "version": "v1",
            },
            {
                "path": f"product/{bcode}/{bcode}_2.jpg",
                "name": f"{bcode}_2.jpg",
                "version": "v2",
            },
        ],
    )
    listed = existing_product_image_urls("ABC")
    assert len(listed) == 2
    assert "ABC.jpg" in listed[0] and "v=v1" in listed[0]
    assert "ABC_2.jpg" in listed[1]
    get_explorer_settings.cache_clear()


def test_supabase_api_url_skips_postgres_dsn(monkeypatch):
    from src.handlers import image as image_mod

    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://user:pass@db.host:5432/postgres")
    assert image_mod._supabase_api_url() == ""
    monkeypatch.setenv("SUPABASE_URL", "https://ok.supabase.co")
    assert image_mod._supabase_api_url() == "https://ok.supabase.co"


def test_api_product_photo_slot_streams_image(monkeypatch):
    from app.routers import parts9_explorer as router

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    get_explorer_settings.cache_clear()
    monkeypatch.setattr(
        router,
        "_require",
        lambda request: (type("I", (), {"display_name": "t", "line_user_id": "u"})(), None),
    )

    class _Resp:
        def __init__(self):
            self.headers = {"Content-Type": "image/jpeg"}

        def read(self):
            return b"\xff\xd8fakejpeg"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=20):
        assert "15050562.jpg" in getattr(req, "full_url", str(req))
        return _Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    out = router.api_product_photo_slot(object(), "15050562", 1)
    assert out.status_code == 200
    assert out.media_type == "image/jpeg"
    assert out.body.startswith(b"\xff\xd8")
    get_explorer_settings.cache_clear()


def test_pv_sql_matches_note_and_voucher():
    sql = _DOC_SPECS["pv"]["header"]
    assert "NOTENO" in sql
    assert "VOUCNO" in sql
    assert "NOTENO" in _DOC_SPECS["pi"]["header"]


def test_rv_sql_avoids_rcptno_in_primary_scan():
    """RCPTNO OR on RVMAS table-scans and blocks under KACC locks."""
    sql = _DOC_SPECS["rv"]["header"]
    assert "VOUCNO" in sql
    assert "WITH (NOLOCK)" in sql
    assert "RCPTNO" not in sql.split("WHERE", 1)[-1]
    assert "WITH (NOLOCK)" in _DOC_SPECS["rv"]["lines"]


def test_explorer_page_has_theme_toggle():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})
    assert "<title>ค้นหา</title>" in html
    assert "<h1>ค้นหา</h1>" in html
    assert "PARTS9 explorer" not in html
    assert 'id="themeBtn"' in html
    assert 'data-theme' in html
    assert "kcw.parts9.theme" in html
    assert 'html[data-theme="light"]' in html
    assert 'html[data-theme="dark"]' in html


def test_parse_oem_mcode_and_code1():
    oem = parse_query("12371-0L040")
    assert oem.kind == "product"
    assert oem.want_product is True
    assert oem.bcode_prefix is None
    assert oem.text_terms == ["12371-0L040"]

    mfr = parse_query("ME201571")
    assert mfr.kind == "product"
    assert mfr.want_product is True
    assert mfr.text_terms == ["ME201571"]

    labeled = parse_query("oem 90915-YZZD3")
    assert labeled.kind == "product"
    assert labeled.text_terms == ["90915-YZZD3"]
    assert parse_query("mcode MD075760").text_terms == ["MD075760"]
    assert parse_query("เบอร์แท้ 12371-0L040").text_terms == ["12371-0L040"]

    assert parse_query("I").code1 == "I"
    assert parse_query("K").code1 == "K"
    assert parse_query("code1 I").code1 == "I"
    assert parse_query("ประเภท K").code1 == "K"
    combo = parse_query("I 6201")
    assert combo.kind == "product"
    assert combo.code1 == "I"
    assert combo.sizes == ["6201"]

    # Known bill prefixes stay documents
    assert parse_query("KCPN6901-12").kind == "document"
    assert parse_query("PO6905-392").want_product is False

    # Warehouse bins that share SI-looking prefixes must stay product searches
    # (e.g. LOCATION1=3T-1-1 — bare startswith("3T") used to route these to SI).
    loc = parse_query("3T-1-1")
    assert loc.kind == "product"
    assert loc.want_product is True
    assert loc.doc_kind is None
    assert loc.text_terms == ["3T-1-1"]
    assert infer_doc_kind("3T-1-1") is None
    assert parse_query("TF-2-3").kind == "product"
    assert parse_query("8K69-0013225").kind == "document"
    assert parse_query("3T69-0013225").doc_kind == "si"


def test_product_search_matches_pcode_mcode_and_code1():
    from src.parts9_explorer.search import _term_match_sql

    sql = _term_match_sql("t0")
    assert "PCODE LIKE :t0" in sql
    assert "MCODE LIKE :t0" in sql
    assert "ACODE LIKE :t0" in sql
    assert "CODE1" in sql
    assert "LOCATION1" in sql
    assert "LOCATION2" in sql
    assert "REMARKS" in sql
    assert ":t0n" in sql
    sized = _term_match_sql("sz1", include_size_slot=1)
    assert "SIZE1" in sized
    assert "PCODE LIKE :sz1" in sized
    primary = _term_match_sql("t0", include_remarks=False)
    assert "REMARKS" not in primary


def test_product_search_includes_acode_column():
    from src.parts9_explorer.search import PRODUCT_COLS

    assert "ACODE" in PRODUCT_COLS
    assert "OEM" in PRODUCT_COLS
    assert "REMARKS" in PRODUCT_COLS


def test_normalize_part_token_strips_dash_and_space():
    from src.parts9_explorer.search import _normalize_part_token

    assert _normalize_part_token("123-456 78") == "12345678"
    assert _normalize_part_token("  AB-12 ") == "AB12"


def test_search_products_includes_remarks_and_ranks_lower(monkeypatch):
    from src.parts9_explorer.search import search_products

    captured: dict = {}

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            captured["params"] = dict(params)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(
        "src.parts9_explorer.search.get_site_engine",
        lambda site: FakeEngine(),
    )
    search_products("33740-80290", site="hq", sort="relevance")
    sql = captured["sql"]
    params = captured["params"]
    assert "REMARKS" in sql
    assert "_MATCH_VIA_REMARKS" in sql
    assert "ELSE 4 END" in sql
    assert params["t0"] == "%33740-80290%"
    assert params["t0n"] == "%3374080290%"

    # Digit BCODE-prefix path also OR-matches REMARKS (no duplicates via single SELECT).
    search_products("15001234", site="hq", sort="relevance")
    sql = captured["sql"]
    assert "REMARKS" in sql
    assert captured["params"]["bcode_any"] == "%15001234%"
    assert captured["params"]["bcode_anyn"] == "%15001234%"


def test_search_products_shop_only_filter(monkeypatch):
    from src.parts9_explorer.search import search_products

    captured: dict = {}

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(
        "src.parts9_explorer.search.get_site_engine", lambda site: FakeEngine()
    )
    search_products("22011604", site="hq", include_skip=True)
    assert "STATUS = 1" in captured["sql"]
    search_products("22011604", site="hq", include_skip=True, shop_only=False)
    assert "STATUS = 1" not in captured["sql"]


def test_exact_bcode_candidate_requires_full_code():
    from src.parts9_explorer.search import exact_bcode_candidate

    assert exact_bcode_candidate("22010585") == "22010585"
    assert exact_bcode_candidate(" 22010585 ") == "22010585"
    assert exact_bcode_candidate("22010585A") == "22010585A"
    assert exact_bcode_candidate("6207") is None
    assert exact_bcode_candidate("1500123") is None
    assert exact_bcode_candidate("33740-80290") is None


def test_exact_bcode_skips_string_search(monkeypatch):
    from src.parts9_explorer.search import search_products

    calls: list[str] = []

    class FakeResult:
        def __init__(self, rows):
            self._rows = rows

        def mappings(self):
            return self

        def all(self):
            return self._rows

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            sql_text = str(sql)
            calls.append(sql_text)
            if "LTRIM(RTRIM(BCODE)) = :bcode" in sql_text and "LIKE" not in sql_text:
                return FakeResult(
                    [
                        {
                            "BCODE": "22010585",
                            "DESCR": "ลูกปืน",
                            "PCODE": "",
                            "MCODE": "",
                            "BRAND": "",
                            "MODEL": "",
                            "ACODE": "",
                            "CODE1": "I",
                            "SIZE1": "",
                            "SIZE2": "",
                            "SIZE3": "",
                            "UI1": "",
                            "UI2": "",
                            "MTP2": None,
                            "QTYOH2": 4,
                            "QTYMIN": 0,
                            "QTYGET": 0,
                            "PRICE1": 130,
                            "PRICE2": None,
                            "PRICE3": None,
                            "PRICE4": None,
                            "PRICE5": None,
                            "PRICEM1": None,
                            "PRICEM2": None,
                            "PRICEM3": None,
                            "PRICEM4": None,
                            "PRICEM5": None,
                            "COSTLAST": 80,
                            "COSTNET": 80,
                            "VENDOR": "",
                            "OEM": "",
                            "LOCATION1": "A1",
                            "LOCATION2": "",
                            "CANCELED": "N",
                            "REMARKS": "",
                            "_MATCH_VIA_REMARKS": 0,
                        }
                    ]
                )
            return FakeResult([])

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(
        "src.parts9_explorer.search.get_site_engine",
        lambda site: FakeEngine(),
    )
    monkeypatch.setattr(
        "src.parts9_explorer.search._enrich_with_vendor_names",
        lambda products: products,
    )
    hits, err = search_products("22010585", site="hq", include_skip=True)
    assert err is None
    assert [h["bcode"] for h in hits] == ["22010585"]
    assert any("LTRIM(RTRIM(BCODE)) = :bcode" in sql and "LIKE" not in sql for sql in calls)
    assert not any("LIKE" in sql for sql in calls)


def test_exact_bcode_miss_falls_back_to_string_search(monkeypatch):
    from src.parts9_explorer.search import search_products

    captured: dict = {}

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            captured["params"] = dict(params)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(
        "src.parts9_explorer.search.get_site_engine",
        lambda site: FakeEngine(),
    )
    search_products("22010585", site="hq", sort="relevance")
    assert "LIKE" in captured["sql"]
    assert captured["params"]["bcode_any"] == "%22010585%"


def test_serialize_product_remarks_only_when_matched_via_remarks():
    from src.parts9_explorer.search import _serialize_product

    base = {
        "BCODE": "15001234",
        "DESCR": "ลูกปืน",
        "PCODE": "",
        "MCODE": "",
        "BRAND": "",
        "MODEL": "",
        "ACODE": "",
        "CODE1": "I",
        "SIZE1": "",
        "SIZE2": "",
        "SIZE3": "",
        "UI1": "ลูก",
        "UI2": "",
        "MTP2": None,
        "QTYOH2": 1,
        "QTYMIN": 0,
        "QTYGET": 0,
        "LOCATION1": "",
        "LOCATION2": "",
        "CANCELED": "N",
        "OEM": "",
        "VENDOR": "",
        "REMARKS": "เบอร์เพิ่ม 33740-80290",
        "_MATCH_VIA_REMARKS": 1,
    }
    hit = _serialize_product(base, site="hq")
    assert hit["matched_via_remarks"] is True
    assert "33740-80290" in hit["remarks"]

    primary = _serialize_product({**base, "_MATCH_VIA_REMARKS": 0}, site="hq")
    assert primary["matched_via_remarks"] is False
    assert primary["remarks"] == ""


def test_serialize_product_includes_acode():
    from src.parts9_explorer.search import _serialize_product

    row = {
        "BCODE": "15001234",
        "DESCR": "ลูกปืน",
        "PCODE": "",
        "MCODE": "",
        "BRAND": "",
        "MODEL": "",
        "ACODE": "ลป",
        "CODE1": "I",
        "SIZE1": "20",
        "SIZE2": "47",
        "SIZE3": "14",
        "UI1": "ลูก",
        "UI2": "",
        "MTP2": None,
        "QTYOH2": 5,
        "QTYMIN": 0,
        "LOCATION1": "13P-4-13",
        "LOCATION2": "B",
        "CANCELED": "N",
        "OEM": "Y",
        "VENDOR": "PA",
    }
    out = _serialize_product(row, site="hq")
    assert out["acode"] == "ลป"
    assert out["oem"] == "Y"
    assert out["oem_label"] == "แท้"
    assert out["vendor"] == "PA"
    assert out["location1"] == "13P-4-13"
    assert out["location2"] == "B"
    assert out["location"] == "13P-4-13 / B"
    assert out["location_hq"] == "13P-4-13 / B"
    assert out["location_syp"] == ""


def test_oem_label_only_for_y_n():
    from src.parts9_explorer.search import _oem_label

    assert _oem_label("Y") == "แท้"
    assert _oem_label("n") == "ไม่แท้"
    assert _oem_label("") is None
    assert _oem_label("YY") is None


def test_enrich_with_peer_location_fills_other_site(monkeypatch):
    from src.parts9_explorer import search as search_mod

    products = [
        {
            "bcode": "01010023",
            "location": "13P-4-13",
            "qtyoh2": 6.0,
        }
    ]
    monkeypatch.setattr(
        search_mod,
        "_fetch_peer_locations",
        lambda bcodes, *, peer: {
            "01010023": {
                "location1": "T0-4-4",
                "location2": "",
                "location": "T0-4-4",
                "qtyoh2": 3.0,
            }
        },
    )
    out = search_mod._enrich_with_peer_location(products, site="hq")
    assert out[0]["location_hq"] == "13P-4-13"
    assert out[0]["location_syp"] == "T0-4-4"
    assert out[0]["qtyoh2_hq"] == 6.0
    assert out[0]["qtyoh2_syp"] == 3.0


def test_explorer_page_shows_location_bits():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True}, "syp": {}})
    assert "function locBits(p)" in html
    assert 'bits.push("HQ "' in html
    assert 'bits.push("SYP "' in html
    assert "location_hq" in html
    assert "location_syp" in html
    assert "จัดการสินค้า" in html
    assert 'data-hist-tab=\'order\'' in html
    assert "histSite" in html
    assert "insightHtml" in html
    assert "สต็อกคงเหลือ" in html
    assert "productCardHtml" in html
    assert "productResultsHtml" in html
    assert "results-table" in html
    assert "card compact" in html
    assert "ราคาขาย 1" in html
    assert "c-price-lbl" in html
    assert "c-price-val" in html
    # Label and amount are separate spans so "ราคาขาย 1" + "1,000" is not read as "11,000".
    assert "price-lbl" in html
    assert "price-val" in html
    assert " บาท" in html
    assert "ราคาขาย 1 " not in html.split("function fmtPrices")[1].split("function codeBits")[0]
    assert "ชื่อบริษัท" in html
    assert "หน่วยใหญ่" in html
    assert "กลุ่มสินค้า (CODE1)" not in html and "รหัสคุม" in html
    assert "toggleDetailPane" in html
    assert "detail-collapsed" in html
    assert "--shell-max:1560px" in html
    assert "clamp(280px, 38vw, 560px)" in html
    assert "--detail-bg:#f4f6f8" in html
    assert "detail-stack" in html
    assert "detail-card detail-card-main" in html
    assert "Insight และประวัติ" in html
    assert 'class="shell"' in html
    # Results table: no OEM badge / unit column; unit stays beside stock qty.
    assert "nth-child(even)" in html
    # Selected row highlight must beat zebra (even rows) — :not(.active) on zebra.
    assert "nth-child(even):not(.active)" in html
    assert "tr.result-sel.active td" in html
    assert "cell-price" in html
    assert "cell-pcode" in html
    assert "cell-mcode" in html
    assert "min-width:62rem" in html
    assert ".results-table .col-pcode { width:8rem; }" in html
    assert ".results-table .col-mcode { width:8.5rem; }" in html
    assert ".results-table .col-stock { width:7rem; }" in html
    # 2-line clip via max-height — never display:-webkit-box on td (breaks columns).
    assert "max-height:2.7em" in html
    assert "display:-webkit-box" not in html
    assert "display:block; color:var(--muted)" in html
    # Stock location must wrap fully — never ellipsis-clipped.
    assert ".cell-stock .loc" in html
    assert "text-overflow:ellipsis" not in html.split(".cell-stock .loc")[1].split("}")[0]
    assert "stockCellHtml" in html
    assert "display:block" in html
    assert "stock-total" not in html
    assert "price-main" in html
    assert 'class=\'num\'>ราคาขาย</th><th>หน่วย</th>' not in html
    assert "stockCard(\"รวมบริษัท\"" in html
    assert "grid-template-columns:repeat(3,minmax(0,1fr))" in html
    assert ".detail-main-row.has-photos { grid-template-columns:minmax(0,1fr) minmax(0,40%); }" in html
    assert "+oemBadge(p)" not in html.split("function showP")[0]
    # Reorder/lot stay in order tab, not main detail overview.
    assert "omit from main detail" in html or "Tab การสั่งซื้อ" in html
    assert 'overview-block\'><h3>จุดสั่ง / ล็อต</h3>' not in html


def test_explorer_page_uses_hq_syp_labels():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {"ok": True}})
    assert ">HQ</option>" in html
    assert ">SYP</option>" in html
    assert "สำนักงานใหญ่" not in html
    assert "HQ SQL" in html
    assert "SYP SQL" in html


def test_search_products_applies_category_filter(monkeypatch):
    from sqlalchemy import text

    from src.parts9_explorer.search import search_products

    captured: dict = {}

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            captured["params"] = dict(params)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(
        "src.parts9_explorer.search.get_site_engine",
        lambda site: FakeEngine(),
    )
    search_products("6207", site="hq", category="15")
    assert "LEFT(LTRIM(RTRIM(BCODE)), 2) = :category" in captured["sql"]
    assert captured["params"]["category"] == "15"


def test_search_products_sort_by_price_and_bcode(monkeypatch):
    from src.parts9_explorer.search import search_products

    captured: dict = {}

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            captured["params"] = dict(params)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(
        "src.parts9_explorer.search.get_site_engine",
        lambda site: FakeEngine(),
    )
    search_products("6207", site="hq", sort="price")
    assert "PRICE1" in captured["sql"]
    assert "ISNUMERIC" in captured["sql"]
    assert "TRY_CONVERT" not in captured["sql"]
    assert "ASC" in captured["sql"]
    assert "exact" not in captured["params"]

    search_products("6207", site="hq", sort="bcode_desc")
    assert "ORDER BY BCODE DESC" in captured["sql"]

    search_products("6207", site="hq", sort="relevance")
    assert ":exact" in captured["sql"]
    assert captured["params"]["exact"] == "6207"


def test_product_order_sql_keys():
    from src.parts9_explorer.search import PRODUCT_SORT_KEYS, _product_order_sql

    assert "price" in PRODUCT_SORT_KEYS
    assert "bcode" in PRODUCT_SORT_KEYS
    sql, needs = _product_order_sql("price_desc")
    assert "DESC" in sql
    assert "ISNUMERIC" in sql
    assert "TRY_CONVERT" not in sql
    assert needs is False
    sql, needs = _product_order_sql("bogus")
    assert needs is True
    assert ":exact" in sql


def test_product_sort_text_columns_and_peer_qty():
    from src.parts9_explorer.search import (
        PRODUCT_SORT_KEYS,
        _product_order_sql,
        _resolve_sort,
        _sort_by_peer_qty,
    )

    for key in ("brand", "model_desc", "pcode", "mcode_desc", "qty_hq", "qty_syp_desc"):
        assert key in PRODUCT_SORT_KEYS
    sql, needs = _product_order_sql("brand_desc")
    assert "BRAND" in sql and "DESC" in sql and needs is False
    assert _resolve_sort("qty_hq_desc", "hq") == ("qty_desc", None)
    assert _resolve_sort("qty_syp", "hq") == ("relevance", "qty_syp")
    assert _resolve_sort("qty_hq", "syp") == ("relevance", "qty_hq")

    rows = [
        {"bcode": "A", "qtyoh2_syp": 2.0},
        {"bcode": "B", "qtyoh2_syp": None},
        {"bcode": "C", "qtyoh2_syp": 10.0},
    ]
    assert [r["bcode"] for r in _sort_by_peer_qty(rows, "qty_syp_desc")] == ["C", "A", "B"]
    assert [r["bcode"] for r in _sort_by_peer_qty(rows, "qty_syp")] == ["A", "C", "B"]


def test_search_products_peer_qty_sort_applies_before_limit(monkeypatch):
    from src.parts9_explorer import search as search_mod

    captured: dict = {}
    bcodes = [f"{i:04d}" for i in range(60)]

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return [{"BCODE": b, "DESCR": b, "QTYOH2": 1} for b in bcodes]

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(search_mod, "get_site_engine", lambda site: FakeEngine())
    monkeypatch.setattr(
        search_mod,
        "_fetch_peer_locations",
        lambda codes, *, peer: {
            b: {"location": "", "qtyoh2": float(i)} for i, b in enumerate(bcodes)
        },
    )
    monkeypatch.setattr(search_mod, "_enrich_with_vendor_names", lambda p: p)
    out, err = search_mod.search_products("abc", site="hq", sort="qty_syp_desc")
    assert err is None
    assert "TOP 5000" in captured["sql"]
    assert len(out) == 50
    assert out[0]["bcode"] == "0059"


def test_search_products_ignores_invalid_category(monkeypatch):
    from src.parts9_explorer.search import search_products

    captured: dict = {}

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            captured["params"] = dict(params)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr(
        "src.parts9_explorer.search.get_site_engine",
        lambda site: FakeEngine(),
    )
    search_products("6207", site="hq", category="99")
    assert "category" not in captured["params"]


def test_explorer_page_has_category_select():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})
    assert 'id="category"' in html
    assert 'id="categoryField"' in html
    assert "initCategorySelect" in html
    assert "mode-product" in html
    assert "isProductMode" in html
    assert '"15": "ลูกปืน"' in html
    assert "ชื่อย่อ" in html
    assert "นมฮPT" in html


def test_explorer_page_sorts_by_column_headers():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})
    assert 'id="sort"' in html
    assert "<select id=\"sort\"" not in html
    assert 'id="sortField"' not in html
    assert 'id="productFilters"' in html
    assert 'sortTh("price"' in html
    assert 'sortTh("qty_syp"' in html
    assert "sort-ico" in html
    assert "sortReset" in html
    assert "&sort=" in html


def test_explorer_page_mentions_oem_and_code1():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})
    assert "เบอร์แท้" in html
    assert "เบอร์โรงงาน" in html
    assert "PCODE" in html
    assert "MCODE" in html
    assert "p.model" in html
    assert "function sizeBits" in html
    assert "หมายเหตุ" in html
    assert "function highlightRemark" in html
    assert "matched_via_remarks" in html


def test_pack_note_only_pv_uses_noteno():
    packed = _pack_doc(
        "pv",
        "hq",
        {"VOUCNO": "", "NOTENO": "103772300", "ACCTNAME": "STATE"},
        [],
    )
    assert packed["docno"] == "103772300"
    assert packed["kind_label"] == "โน้ตจ่าย NP"


def test_explorer_page_hides_pyodbc_timeout():
    html = page(
        user_name="t",
        site="hq",
        probes={
            "hq": {"ok": True, "server": "KSS"},
            "syp": {
                "ok": False,
                "error": "(pyodbc.OperationalError) ('HYT00', 'Login timeout expired')",
            },
        },
    )
    assert "HQ SQL KSS" in html
    assert "SYP SQL down" in html
    assert "HYT00" not in html
    assert "pyodbc" not in html


def test_format_sql_timeout_is_short():
    from src.parts9_explorer.db import format_sql_error

    msg = format_sql_error(
        Exception("(pyodbc.OperationalError) ('HYT00', '[HYT00] Login timeout expired')"),
        site="syp",
    )
    assert "HYT00" not in msg
    assert "pyodbc" not in msg
    assert "SYP SQL" in msg
    assert "ไม่เชื่อมต่อ" in msg


def _explorer_html():
    return page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})


def test_explorer_page_uses_thai_headers_and_formats_billamt():
    html = _explorer_html()
    assert 'BILLAMT:"ยอดบิล"' in html
    assert 'JOURTYPE:"ประเภทสมุด"' in html
    assert 'NOTENO:"เลขโน้ต"' in html
    assert 'LINE:"ลำดับ"' in html
    assert 'BCODE:"รหัสสินค้า"' in html
    assert 'DETAIL:"รายละเอียด"' in html
    assert 'QTY:"จำนวน"' in html
    assert 'UI:"หน่วย"' in html
    assert 'PRICE:"ราคา"' in html
    assert 'AMOUNT:"จำนวนเงิน"' in html
    assert "MONEY_KEYS.has(k) ? money(obj[k])" in html
    assert 'if (c === "LINE") return "<td>"+(i+1)+"</td>"' in html
    assert 'minimumFractionDigits: 2' in html


def test_explorer_page_has_insight_v12_layout():
    html = page(user_name="t", site="hq", probes={"hq": {"ok": True, "server": "KSS"}, "syp": {}})
    assert "insightHtml" in html
    assert "hist-rec" in html
    assert "ibars" in html
    assert "สต็อกคงเหลือ" in html
    # Stock boxes live in main product detail only — not duplicated in Insight.
    insight_fn = html.split("function insightHtml", 1)[1].split("function fmtSuggestEvidence", 1)[0]
    assert '<h3>สต็อกคงเหลือ</h3>' not in insight_fn
    assert "class='istock'" not in insight_fn
    assert "Safety Stock" in html
    assert "L ที่ตั้งไว้" in html
    assert "จุดสั่งแนะนำ" in html
    assert "monthly_sales" in html
    assert "insight-dash" not in html
    assert "hist-tabs" in html
    assert "histSite" in html
    assert "ประวัติซื้อ" in html
    assert "ประวัติขาย" in html
    assert "การสั่งซื้อ" in html
    assert "purchaseRowsHtml" in html
    assert "bill_label" in html  # creditor bill label; BILLNO kept for drill-down
    assert "salesRowsHtml" in html
    assert "/parts9/api/history/" in html
    assert "hist-table" in html
    assert "จัดการสินค้า" in html


def test_redact_trade_history_strips_purchase_price_and_sales_cost():
    purchase = redact_trade_history(
        {
            "kind": "purchase",
            "rows": [{"billno": "PI1", "price": 10, "amount": 20, "qty": 2, "acctname": "A"}],
        }
    )
    assert purchase["rows"][0]["qty"] == 2
    assert purchase["rows"][0]["acctname"] == "A"
    assert "price" not in purchase["rows"][0]
    assert "amount" not in purchase["rows"][0]
    sales = redact_trade_history(
        {
            "kind": "sales",
            "rows": [{"billno": "SI1", "price": 30, "cost": 10, "profit": 20, "qty": 1}],
        }
    )
    assert sales["rows"][0]["price"] == 30
    assert "cost" not in sales["rows"][0]
    assert "profit" not in sales["rows"][0]


def test_monthly_customer_sales_from_snap():
    from src.parts9_explorer.insights import monthly_customer_sales

    rows = monthly_customer_sales("22010585", n_months=11)
    if not rows:
        # Snap may be absent in CI — skip soft
        return
    assert len(rows) == 11
    assert "ym" in rows[0] and "qty" in rows[0]
    assert rows[0]["ym"] < rows[-1]["ym"]


def test_explorer_js_renders_comma_billamt_and_sequential_lines(tmp_path):
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        raise AssertionError("node is required to verify explorer money/LINE rendering")
    html = _explorer_html()
    start = html.index("const STATUS_TH")
    end = html.index("function jumpProduct")
    helpers = html[start:end]
    script = helpers + r"""
const header = {
  JOURTYPE: "NP", VOUCED: "N", NOTED: "Y", NOTEDATE: "2026-08-22",
  NOTENO: "ABC7/69", ACCTNO: "123", ACCTNAME: "บจก. ทดสอบ",
  BILLCNT: "5", BILLAMT: "31809.14", CANCELED: "N"
};
const lines = [
  {LINE:"10", BCODE:"2201", DETAIL:"สายพาน", QTY:"2", UI:"เส้น", PRICE:"1000.5", AMOUNT:"2001"},
  {LINE:"20", BCODE:"2202", DETAIL:"สายพาน 2", QTY:"1", UI:"เส้น", PRICE:"50", AMOUNT:"50"},
];
process.stdout.write(JSON.stringify({
  kv: kvTable(header),
  table: lineTable(lines, ["LINE","BCODE","DETAIL","QTY","UI","PRICE","AMOUNT"]),
  money: money("31809.14"),
  lineLabel: colTh("LINE"),
}));
"""
    script_path = tmp_path / "render_explorer.js"
    script_path.write_text(script, encoding="utf-8")
    result = subprocess.run([node, str(script_path)], capture_output=True, text=True, check=True)
    out = json.loads(result.stdout)
    assert "31,809.14" in out["money"]
    assert "ยอดบิล" in out["kv"]
    assert "ประเภทสมุด" in out["kv"]
    assert "เลขโน้ต" in out["kv"]
    assert "ชื่อบัญชี" in out["kv"]
    assert "BILLAMT" not in out["kv"]
    assert "JOURTYPE" not in out["kv"]
    assert "31,809.14" in out["kv"]
    assert "31809.14" not in out["kv"]
    assert out["lineLabel"] == "ลำดับ"
    assert "<th>ลำดับ</th>" in out["table"]
    assert "<th>รหัสสินค้า</th>" in out["table"]
    assert "<th>รายละเอียด</th>" in out["table"]
    assert "<th>LINE</th>" not in out["table"]
    assert "<th>BCODE</th>" not in out["table"]
    assert "<td>1</td>" in out["table"]
    assert "<td>2</td>" in out["table"]
    assert "<td>10</td>" not in out["table"]
    assert "<td>20</td>" not in out["table"]


def test_fifo_yearly_weighted_average_skips_uncosted():
    yearly = build_yearly(
        [
            {"yr": 2024, "status": "OK", "units": 10, "ext": 100},
            {"yr": 2024, "status": "PARTIAL", "units": 10, "ext": 50},
            {"yr": 2024, "status": "UNCOSTED", "units": 5, "ext": None},
            {"yr": 2023, "status": "OK", "units": 4, "ext": 20},
        ],
        years=[2023, 2024, 2025],
    )
    by_year = {row["year"]: row for row in yearly}
    assert by_year[2024]["unit_cost"] == 7.5
    assert by_year[2024]["units"] == 25
    assert by_year[2024]["ext_cost"] == 150
    assert by_year[2024]["uncosted_share"] == 0.2
    assert by_year[2023]["unit_cost"] == 5
    assert by_year[2025]["unit_cost"] is None
    assert by_year[2025]["units"] == 0
    assert last_calendar_years(5, today=date(2026, 10, 5)) == [2022, 2023, 2024, 2025, 2026]


def test_fifo_hq_line_uses_rebuilt_cost_and_margin():
    sales = [{"ID": "10", "BILLDATE": "2024-01-02", "QTY": "2", "AMOUNT": "100"}]
    exact = {10: {"fifo_unit_cost": 20, "fifo_ext_cost": 40, "status": "OK"}}
    out = attach_line_costs("hq", sales, exact, [{"year": 2024, "unit_cost": 1}], 9)
    assert out[0]["FIFO_UNIT"] == 20
    assert out[0]["FIFO_EXT"] == 40
    assert out[0]["FIFO_STATUS"] == "OK"
    assert out[0]["MARGIN"] == 60.0


def test_fifo_syp_line_uses_hq_year_average_then_on_hand():
    yearly = [{"year": 2024, "unit_cost": 12.5}, {"year": 2023, "unit_cost": None}]
    sales = [
        {"ID": "1", "BILLDATE": "2024-06-01", "QTY": "4", "AMOUNT": "100"},
        {"ID": "2", "BILLDATE": "2023-06-01", "QTY": "2", "AMOUNT": "50"},
    ]
    exact = {1: {"fifo_unit_cost": 99, "fifo_ext_cost": 99, "status": "OK"}}
    out = attach_line_costs("syp", sales, exact, yearly, 8)
    assert out[0]["FIFO_UNIT"] == 12.5
    assert out[0]["FIFO_EXT"] == 50
    assert out[0]["FIFO_STATUS"] == "HQ"
    assert out[0]["MARGIN"] == 50.0
    assert out[1]["FIFO_UNIT"] == 8
    assert out[1]["FIFO_EXT"] == 16
    assert out[1]["FIFO_STATUS"] == "HQ"
    assert out[1]["MARGIN"] == 68.0


def test_fifo_benchmarks_compare_with_old_costs():
    bench = build_benchmarks(110, 100, 90)
    assert bench["costlast"] == 100
    assert "costavg" not in bench
    assert bench["insight_avg_buy"] == 90
    assert bench["vs_on_hand"]["costlast_pct"] == 10.0
    assert bench["vs_on_hand"]["insight_avg_buy_pct"] == 22.2
    yearly = annotate_yearly([{"year": 2025, "unit_cost": 90}], 100, 80)
    assert yearly[0]["vs_costlast_pct"] == -10.0
    assert yearly[0]["vs_costavg_pct"] == 12.5
    assert insight_avg_buy({"insight": {"dashboard": {"price_margin": {"avg_buy": 12.5}}}}) == 12.5


def test_only_admin_and_exec_see_explorer_cost(monkeypatch):
    groups = {"Uadmin": "admin", "Uexec": " EXEC ", "Ustaff": "staff"}

    def fake_access(_engine, uid):
        return {"access_group": groups.get(uid, "")}

    monkeypatch.setattr("src.access.helper.get_line_access", fake_access)
    monkeypatch.setattr("src.db.engine.get_engine", lambda: object())
    assert can_see_explorer_cost("Uadmin") is True
    assert can_see_explorer_cost("Uexec") is True
    assert can_see_explorer_cost("Ustaff") is False
    assert can_see_explorer_cost("Uunknown") is False
    assert can_see_explorer_cost("tailscale") is True
    assert can_see_explorer_cost("") is False


def test_only_admin_can_delete_explorer_product(monkeypatch):
    groups = {"Uadmin": "admin", "Uexec": "exec", "Ustaff": "staff"}

    def fake_access(_engine, uid):
        return {"access_group": groups.get(uid, "")}

    monkeypatch.setattr("src.access.helper.get_line_access", fake_access)
    monkeypatch.setattr("src.db.engine.get_engine", lambda: object())
    assert can_delete_explorer_product("Uadmin") is True
    assert can_delete_explorer_product("Uexec") is False
    assert can_delete_explorer_product("Ustaff") is False
    assert can_delete_explorer_product("tailscale") is False
    assert "const CAN_DELETE_PRODUCT = false" in page(
        user_name="t", site="hq", probes={"hq": {"ok": True}, "syp": {}}, can_delete_product=False
    )
    assert "const CAN_DELETE_PRODUCT = true" in page(
        user_name="t", site="hq", probes={"hq": {"ok": True}, "syp": {}}, can_delete_product=True
    )
    assert "ลบรหัสสินค้า" in page(
        user_name="t", site="hq", probes={"hq": {"ok": True}, "syp": {}}, can_delete_product=True
    )


def test_redact_removes_cost_and_keeps_selling_price():
    insight = redact_insight(
        {
            "policy": {"margin_pct_12m": 20, "sales_qty_12m": 5},
            "insight": {"margin": {"avg_buy_12m": 10}, "summary": "คงที่"},
        }
    )
    assert "margin_pct_12m" not in insight["policy"]
    assert insight["policy"]["sales_qty_12m"] == 5
    assert "margin" not in insight["insight"]
    assert insight["insight"]["summary"] == "คงที่"
    movement = redact_movement(
        {"sales": [{"PRICE": "10", "AMOUNT": "20", "FIFO_UNIT": 1}], "pi": [{"PRICE": "8", "QTY": "1"}]}
    )
    assert movement["sales"][0]["PRICE"] == "10"
    assert "FIFO_UNIT" not in movement["sales"][0]
    assert "PRICE" not in movement["pi"][0]
    assert movement["pi"][0]["QTY"] == "1"


def test_explorer_page_has_fifo_card():
    html = _explorer_html()
    assert "function renderFifo" in html
    assert "ต้นทุน FIFO" in html
    assert "FIFO_UNIT" in html
    assert "SYP ใช้ต้นทุนเฉลี่ยรายปีของ HQ" in html
    assert "ยังไม่มีต้นทุน FIFO" in html
    assert "COSTAVG" not in html
    assert "ซื้อเฉลี่ย 12 เดือน" in html
    assert "fifo-info" in html
    assert "ทำไมไม่เท่ากัน" in html
    assert "const CAN_SEE_COST = false" in page(
        user_name="t", site="hq", probes={"hq": {"ok": True}, "syp": {}}, can_see_cost=False
    )
    assert "const CAN_SEE_COST = true" in page(
        user_name="t", site="hq", probes={"hq": {"ok": True}, "syp": {}}, can_see_cost=True
    )


def test_serialize_product_includes_qtyget_and_waiting_placeholder():
    from src.parts9_explorer.search import _serialize_product

    out = _serialize_product(
        {
            "BCODE": "03010575",
            "DESCR": "bolt",
            "PCODE": "",
            "MCODE": "",
            "BRAND": "",
            "MODEL": "",
            "ACODE": "",
            "VENDOR": "7POP",
            "CODE1": "",
            "SIZE1": "",
            "SIZE2": "",
            "SIZE3": "",
            "UI1": "ชิ้น",
            "UI2": "",
            "MTP2": None,
            "QTYOH2": 12,
            "QTYMIN": 4,
            "QTYGET": 10,
            "COSTLAST": 5,
            "LOCATION1": "",
            "LOCATION2": "",
            "CANCELED": "N",
        },
        site="hq",
    )
    assert out["qtyget"] == 10.0
    assert out["qtymin"] == 4.0
    assert out["vendor"] == "7POP"
    assert out["waiting"] is None


def test_default_waiting_qty_prefers_lot_then_gap():
    from src.parts9_explorer.writes import _default_waiting_qty

    assert _default_waiting_qty(qtyget=12, qtymin=4, qtyoh=1) == 12
    assert _default_waiting_qty(qtyget=0, qtymin=10, qtyoh=3) == 7
    assert _default_waiting_qty(qtyget=0, qtymin=2, qtyoh=5) == 1
    assert _default_waiting_qty(qtyget=None, qtymin=None, qtyoh=0) == 1


def test_put_in_waiting_force_insert_above_l(monkeypatch):
    from src.parts9_explorer import writes as writes_mod

    class _Result:
        def __init__(self, row=None, scalar=None, rowcount=1):
            self._row = row
            self._scalar = scalar
            self.rowcount = rowcount

        def mappings(self):
            return self

        def first(self):
            return self._row

        def scalar(self):
            return self._scalar

    class _Conn:
        def __init__(self):
            self.inserted = None

        def execute(self, sql, params=None):
            statement = str(sql)
            if "FROM dbo.ICLOW" in statement and "WHERE LTRIM" in statement:
                return _Result(scalar=None)
            if "FROM dbo.ICMAS" in statement and "QTYGET" in statement:
                return _Result(row={"QTYGET": 0, "QTYMIN": 2, "QTYOH2": 99})
            if "INSERT INTO dbo.ICLOW" in statement:
                self.inserted = params
                return _Result(scalar=777)
            if "FROM dbo.ICMAS" in statement:
                return _Result(
                    row={
                        "BCODE": "03010575",
                        "QTYMIN": 2,
                        "QTYGET": 0,
                        "QTYOH2": 99,
                        "COSTLAST": 3,
                        "DESCR": "bolt",
                        "UI1": "ชิ้น",
                    }
                )
            raise AssertionError(statement)

    class _Engine:
        def begin(self):
            from contextlib import contextmanager

            @contextmanager
            def _cm():
                yield conn

            return _cm()

    conn = _Conn()
    monkeypatch.setattr(writes_mod, "_require_stamp", lambda **kwargs: None)
    monkeypatch.setattr(writes_mod, "_engine", lambda site="hq": _Engine())
    monkeypatch.setattr(
        writes_mod,
        "force_insert_waiting_iclow",
        lambda c, **kw: (setattr(conn, "force_kw", kw) or 777),
    )
    monkeypatch.setattr(writes_mod, "open_iclow_id", lambda c, b: None)
    monkeypatch.setattr(writes_mod, "_waiting_visible_on_reader", lambda i, site="hq": True)

    out = writes_mod.put_in_waiting("03010575", site="hq")
    assert out["iclow_id"] == 777
    assert out["qty"] == 1.0  # above L, no lot → 1
    assert conn.force_kw["qtyoh"] == 99.0

    # Saved on one server but invisible to the HQ reader must not say "saved".
    monkeypatch.setattr(writes_mod, "_waiting_visible_on_reader", lambda i, site="hq": False)
    try:
        writes_mod.put_in_waiting("03010575", site="hq")
        assert False, "expected ExplorerWriteError"
    except writes_mod.ExplorerWriteError as exc:
        assert exc.code == "waiting_not_visible"
        assert exc.extra["iclow_id"] == 777


def test_hq_writer_url_uses_parts9_hq_server(monkeypatch):
    from types import SimpleNamespace

    from src.transfer.writers import _engine as eng

    settings = SimpleNamespace(
        pos_mssql_writer_username="w",
        pos_mssql_writer_password="p",
        pos_mssql_server="kss-pc",
        pos_mssql_database="OTHER",
        parts9_hq_server="KSS,1433",
        parts9_hq_database="PARTS9",
        parts9_syp_server="kss-pc",
        parts9_syp_database="PARTS9",
        pos_mssql_driver="drv",
    )
    seen = {}
    monkeypatch.setattr(eng, "get_transfer_settings", lambda: settings)
    monkeypatch.setattr(eng, "pick_mssql_server", lambda s: seen.setdefault("server", s))
    monkeypatch.setattr(eng, "tcp_open", lambda s: True)
    url = eng._writer_odbc_url(site="hq")
    assert seen["server"] == "KSS"
    assert "DATABASE%3DPARTS9" in url


def test_put_in_waiting_rejects_open_row(monkeypatch):
    from src.parts9_explorer import writes as writes_mod
    from src.parts9_explorer.writes import ExplorerWriteError

    class _Result:
        def __init__(self, row=None, scalar=None):
            self._row = row
            self._scalar = scalar

        def mappings(self):
            return self

        def first(self):
            return self._row

        def scalar(self):
            return self._scalar

    class _Conn:
        def execute(self, sql, params=None):
            statement = str(sql)
            if "WHERE ID = :id" in statement:
                return _Result(row={"ID": 42, "QTY": 5, "ORDERED": "N"})
            raise AssertionError(statement)

    class _Engine:
        def begin(self):
            from contextlib import contextmanager

            @contextmanager
            def _cm():
                yield _Conn()

            return _cm()

    monkeypatch.setattr(writes_mod, "_require_stamp", lambda **kwargs: None)
    monkeypatch.setattr(writes_mod, "_engine", lambda site="hq": _Engine())
    monkeypatch.setattr(writes_mod, "open_iclow_id", lambda c, b: 42)

    try:
        writes_mod.put_in_waiting("03010575", site="hq", qty=3)
        assert False, "expected ExplorerWriteError"
    except ExplorerWriteError as exc:
        assert exc.code == "already_open"
        assert exc.extra.get("iclow_id") == 42


def test_update_waiting_qty_only_to_order(monkeypatch):
    from src.parts9_explorer import writes as writes_mod

    updates = {}

    class _Result:
        def __init__(self, row=None, rowcount=1):
            self._row = row
            self.rowcount = rowcount

        def mappings(self):
            return self

        def first(self):
            return self._row

    class _Conn:
        def execute(self, sql, params=None):
            statement = str(sql)
            if statement.strip().upper().startswith("SELECT"):
                return _Result(
                    row={
                        "ID": 9,
                        "BCODE": "03010575",
                        "QTY": 2,
                        "PRICE": 10,
                        "ORDERED": "N",
                        "RECEIVED": "N",
                        "CANCELED": "N",
                    }
                )
            if "UPDATE dbo.ICLOW" in statement:
                updates.update(params or {})
                return _Result(rowcount=1)
            raise AssertionError(statement)

    class _Engine:
        def begin(self):
            from contextlib import contextmanager

            @contextmanager
            def _cm():
                yield _Conn()

            return _cm()

    monkeypatch.setattr(writes_mod, "_require_stamp", lambda **kwargs: None)
    monkeypatch.setattr(writes_mod, "_engine", lambda site="hq": _Engine())
    out = writes_mod.update_waiting_qty(9, 8, site="hq")
    assert out == {"iclow_id": 9, "site": "HQ", "bcode": "03010575", "qty": 8.0}
    assert updates["qty"] == 8.0
    assert updates["amount"] == 80.0


def test_update_qtyget_sets_value(monkeypatch):
    from src.parts9_explorer import writes as writes_mod

    class _Result:
        def __init__(self, row=None, rowcount=1):
            self._row = row
            self.rowcount = rowcount

        def mappings(self):
            return self

        def first(self):
            return self._row

    class _Conn:
        def execute(self, sql, params=None):
            statement = str(sql)
            if "UPDATE dbo.ICMAS" in statement:
                return _Result(rowcount=1)
            if "SELECT TOP 1 QTYGET" in statement:
                return _Result(row={"QTYGET": 12, "QTYMIN": 4, "QTYOH2": 1})
            raise AssertionError(statement)

    class _Engine:
        def begin(self):
            from contextlib import contextmanager

            @contextmanager
            def _cm():
                yield _Conn()

            return _cm()

    monkeypatch.setattr(writes_mod, "_require_stamp", lambda **kwargs: None)
    monkeypatch.setattr(writes_mod, "_engine", lambda site="hq": _Engine())
    out = writes_mod.update_qtyget("03010575", 12, site="hq")
    assert out["bcode"] == "03010575"
    assert out["qtyget"] == 12.0


def test_explorer_page_has_product_edit_controls():
    html = _explorer_html()
    assert "ใส่รอสั่งซื้อ" in html
    assert "newProductBtn" in html
    assert "/parts9/api/products/" in html
    assert "function openNewProductDlg" in html
    assert "saveLQ" in html


def test_explorer_page_has_photo_lightbox():
    html = _explorer_html()
    assert 'id="photo-overlay"' in html
    assert "function openPhoto" in html
    assert "function closePhoto" in html
    assert "photo-thumb-btn" in html
    assert "data-photo" in html
    assert "ขยายรูปสินค้า" in html
    # Same-origin proxy so SYP can display shared catalog photos.
    assert "function explorerPhotoSrc" in html
    assert "/parts9/api/products/" in html and "/photos/" in html
    assert "function photoSlotUrls" in html


def test_explorer_page_filters_confirmed_substitutes_from_suggestions():
    """Confirmed group peers must not reappear under แนะนำทดแทน (ยังไม่ยืนยัน)."""
    html = _explorer_html()
    sub_fn = html.split("function loadSubPanels", 1)[1].split("$(\"modes\")", 1)[0]
    assert "confirmed" in sub_fn
    assert ".filter(p => !confirmed.has" in sub_fn
    assert "แนะนำทดแทน (ยังไม่ยืนยัน)" in sub_fn
    assert "if (suggestions.length)" in sub_fn


def test_substitutes_manage_page_filters_confirmed_from_suggestions():
    from src.parts9_explorer.ui import substitutes_manage_page

    html = substitutes_manage_page(user_name="t", bcode="30053286")
    render_fn = html.split("function render(data, suggestions)", 1)[1].split(
        "async function refresh()", 1
    )[0]
    assert "pending" in render_fn
    assert ".filter(s => !confirmed.has" in render_fn
    assert "if(pending.length)" in render_fn
    assert "แนะนำทดแทน (ยังไม่ยืนยัน)" in render_fn


# --- จัดการสินค้า: PRICE2–5, หมายเหตุ, เบอร์เพิ่มเติม -----------------------------------


@pytest.fixture(autouse=True)
def _no_supabase_extra_numbers(monkeypatch):
    monkeypatch.setattr(
        "src.parts9_explorer.extra_numbers.search_bcodes_safe", lambda term: []
    )


def test_extra_numbers_reject_duplicates_within_product():
    from src.parts9_explorer.extra_numbers import ExtraNumbersError, clean_numbers

    assert clean_numbers([" ab-12 ", "", "XY 9"], reserved=["P1"]) == ["ab-12", "XY 9"]
    with pytest.raises(ExtraNumbersError) as exc:
        clean_numbers(["AB-12", "ab 12"])
    assert exc.value.code == "duplicate_part_no"
    with pytest.raises(ExtraNumbersError):
        clean_numbers(["203-07150B"], reserved=["20307150b", ""])


class _FakeTable:
    def __init__(self, store):
        self.store = store
        self._op = None
        self._filters = {}
        self._payload = None

    def select(self, *_a):
        self._op = "select"
        return self

    def eq(self, col, val):
        self._filters[col] = val
        return self

    def in_(self, col, vals):
        self._filters[col] = list(vals)
        return self

    def ilike(self, col, pat):
        self._filters[col + "~"] = pat
        return self

    def order(self, *_a):
        return self

    def limit(self, *_a):
        return self

    def delete(self):
        self._op = "delete"
        return self

    def update(self, payload):
        self._op, self._payload = "update", payload
        return self

    def insert(self, payload):
        self._op, self._payload = "insert", payload
        return self

    def execute(self):
        class R:
            data = None

        rows = self.store["rows"]

        def match(r):
            for k, v in self._filters.items():
                if k.endswith("~"):
                    needle = v.strip("%").replace("\\_", "_")
                    if needle not in r.get(k[:-1], ""):
                        return False
                elif isinstance(v, list):
                    if r.get(k) not in v:
                        return False
                elif r.get(k) != v:
                    return False
            return True

        if self._op == "select":
            R.data = sorted([dict(r) for r in rows if match(r)], key=lambda r: (r["sort_rank"], r["id"]))
        elif self._op == "delete":
            self.store["rows"] = [r for r in rows if not match(r)]
        elif self._op == "update":
            for r in rows:
                if match(r):
                    r.update(self._payload)
        elif self._op == "insert":
            self.store["seq"] += 1
            rows.append({**self._payload, "id": self.store["seq"]})
        return R


class _FakeClient:
    def __init__(self):
        self.store = {"rows": [], "seq": 0}

    def schema(self, _name):
        return self

    def from_(self, _name):
        return _FakeTable(self.store)


def test_replace_and_search_extra_numbers():
    from src.parts9_explorer.extra_numbers import (
        list_extra_numbers,
        replace_extra_numbers,
        search_bcodes,
    )

    cli = _FakeClient()
    assert replace_extra_numbers("1501", ["AB-12", "CD34"], client=cli) == ["AB-12", "CD34"]
    # edit one, delete one, add one
    assert replace_extra_numbers("1501", ["AB-12X", "ZZ9"], client=cli) == ["AB-12X", "ZZ9"]
    replace_extra_numbers("1502", ["QQ77"], client=cli)
    assert list_extra_numbers("1501", client=cli) == ["AB-12X", "ZZ9"]
    assert search_bcodes("ab 12x", client=cli) == ["1501"]
    assert search_bcodes("qq-77", client=cli) == ["1502"]
    assert search_bcodes("q", client=cli) == []  # too short


def test_search_products_matches_extra_numbers(monkeypatch):
    from src.parts9_explorer.search import search_products

    captured: dict = {}

    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            captured["sql"] = str(sql)
            captured["params"] = dict(params)
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setattr("src.parts9_explorer.search.get_site_engine", lambda site: FakeEngine())
    monkeypatch.setattr(
        "src.parts9_explorer.extra_numbers.search_bcodes_safe", lambda term: ["1501", "1502"]
    )
    search_products("AB-12", site="hq")
    assert "BCODE)) IN (:t0_xb0, :t0_xb1)" in captured["sql"]
    assert captured["params"]["t0_xb0"] == "1501"


def _capture_update(monkeypatch):
    from src.hq_receive import icmas_create

    captured: dict = {}

    class FakeResult:
        rowcount = 1

        def mappings(self):
            return self

        def first(self):
            return {"BCODE": "1501"}

    class FakeConn:
        def execute(self, sql, params=None):
            if "UPDATE" in str(sql):
                captured["sql"] = str(sql)
                captured["params"] = dict(params)
            return FakeResult()

    class FakeBegin:
        def __enter__(self):
            return FakeConn()

        def __exit__(self, *a):
            return False

    class FakeEngine:
        def begin(self):
            return FakeBegin()

    class Settings:
        write_enabled = True

    monkeypatch.setattr(icmas_create, "get_hq_receive_settings", lambda: Settings())
    monkeypatch.setattr(icmas_create, "writer_engine_for_branch", lambda b: FakeEngine())
    return icmas_create, captured


def test_update_product_sets_other_prices_and_remarks(monkeypatch):
    mod, captured = _capture_update(monkeypatch)
    mod.update_product(
        "1501",
        {"price1": 100, "price2": 90, "price3": None, "price4": "", "remarks": " ใช้แทน 1502 "},
    )
    sql, params = captured["sql"], captured["params"]
    assert "PRICE1 = :price1" in sql
    assert "PRICE2 = :price2" in sql and params["price2"] == 90.0
    assert "PRICE3 = :price3" in sql and params["price3"] is None  # cleared
    assert "PRICE4 = :price4" in sql and params["price4"] is None
    assert "PRICE5" not in sql  # untouched slot keeps its value
    assert params["remarks"] == "ใช้แทน 1502"
    assert "COSTLAST" not in sql and "COSTNET" not in sql


def test_update_product_leaves_prices_and_remarks_when_absent(monkeypatch):
    mod, captured = _capture_update(monkeypatch)
    mod.update_product("1501", {"descr": "x"})
    assert "PRICE" not in captured["sql"]
    assert "REMARKS" not in captured["sql"]


def test_update_from_explorer_validates_and_saves_extra_numbers(monkeypatch):
    from src.parts9_explorer import writes

    saved: dict = {}
    monkeypatch.setattr(
        writes, "update_product", lambda bcode, fields, actor="", site="hq": saved.setdefault("fields", fields) and {"bcode": bcode}
    )
    monkeypatch.setattr(
        "src.parts9_explorer.extra_numbers.replace_extra_numbers",
        lambda code, nums, actor="", client=None: saved.setdefault("extras", (code, nums)) and nums,
    )
    with pytest.raises(writes.ExplorerWriteError) as exc:
        writes.update_product_from_explorer(
            "1501", {"pcode": "P-1", "mcode": "M-1", "extra_numbers": ["X1", "x-1"]}, site="hq"
        )
    assert exc.value.code == "duplicate_part_no"
    with pytest.raises(writes.ExplorerWriteError):
        writes.update_product_from_explorer(
            "1501", {"pcode": "P-1", "mcode": "M-1", "extra_numbers": ["p1"]}, site="hq"
        )
    assert "fields" not in saved  # nothing written when validation fails

    out = writes.update_product_from_explorer(
        "1501", {"pcode": "P-1", "mcode": "M-1", "extra_numbers": ["X1", "Y2"]}, site="hq"
    )
    assert saved["fields"] == {"pcode": "P-1", "mcode": "M-1"}
    assert saved["extras"] == ("1501", ["X1", "Y2"])
    assert out["extra_numbers"] == ["X1", "Y2"]


def test_update_from_explorer_extras_only_skips_icmas(monkeypatch):
    from src.parts9_explorer import writes

    def boom(*a, **k):
        raise AssertionError("ICMAS must not be written")

    monkeypatch.setattr(writes, "update_product", boom)
    monkeypatch.setattr(writes, "_current_part_numbers", lambda code, site="hq": ("", ""))
    monkeypatch.setattr(
        "src.parts9_explorer.extra_numbers.replace_extra_numbers",
        lambda code, nums, actor="", client=None: nums,
    )
    out = writes.update_product_from_explorer("1501", {"extra_numbers": ["A1"]}, site="hq")
    assert out["extra_numbers"] == ["A1"]


def test_manage_form_uses_central_product_form():
    html = page(user_name="t", site="hq", probes={}, can_see_cost=True)
    assert "function renderEditForm" not in html
    assert 'productFormHtml("mp", {mode: "edit"' in html
    assert 'productFormHtml("np", {mode: "new"})' in html
    # Edit: copy-to-new button on top of the form, before the field grid.
    assert html.index("CopyToNew") < html.index("<div class='edit-grid'>")
    # Edit shows current values (no create defaults) and keeps unit/vendor/category read-only.
    # L is editable (per HQ/SYP) with ไม่สั่งเพิ่ม; saved via /qtymin for the selected site.
    assert "function pfValuesForEdit" in html and 'ui: p.ui1 || ""' in html
    assert 'PF_EDIT_LOCKED = ["Ui", "Vendor"]' in html
    assert "pfSetBcode" in html and "BcodeCopy" in html
    assert "ไม่สั่งเพิ่ม (L = -1)" in html and "pfReadL(\"mp\")" in html
    assert 'body: JSON.stringify({site: site, qtymin: Number(newL)})' in html
    # Save logic unchanged: price slots, remarks, extra numbers.
    assert 'body["price"+n] = null' in html
    assert "body.extra_numbers" in html and "body.remarks" in html
    # Photos: collapsible section inside the form.
    assert "Photos'><summary>จัดการรูปสินค้า" in html


def test_new_product_form_layout_copy_and_collapsed_extras():
    html = page(user_name="t", site="hq", probes={}, can_see_cost=True)
    # Reusable form + copy entry points.
    assert "function productFormHtml(px, opts)" in html
    assert "คัดลอกข้อมูลจากสินค้าเดิม" in html
    assert "คัดลอกเพื่อสร้างสินค้าใหม่" in html
    # Field order (2 columns): code|unit, name, model|brand, pcode|mcode, vendor|code1, sizes,
    # cost|price1, price2|price3, loc|L. Prices 4–5 stay in extras.
    order = [
        'หมวดสินค้า"+star', '"Bcode", "รหัสสินค้า"', '"Ui", "หน่วย"', '"Descr", "ชื่อสินค้า"',
        '"Model", "รุ่น"', '"Brand", "ยี่ห้อ"', '"Pcode", "เบอร์แท้"', '"Mcode", "เบอร์โรงงาน"',
        '"Vendor", "เจ้าหนี้"', "+pfCode1FieldHtml(px)", "+pfSizesHtml(px)", '"Cost", "ทุน"', '"Price1", "ราคาขาย 1"',
        '"Price2", "ราคาขาย 2"', '"Price3", "ราคาขาย 3"', '"Loc", "ที่เก็บ"', "+pfLFieldHtml(px)",
    ]
    pos = [html.index(o) for o in order]
    assert pos == sorted(pos)
    assert '"Cost", "ต้นทุน"' not in html
    # Extras live in a <details> that is never auto-opened by filling values.
    assert "<details class='pf-more'" in html and "more.open = hasMore" not in html
    assert "ราคาขายอื่น 4–5" in html and "ราคาขายอื่น 2–5" not in html
    assert 'for (let n = 4; n <= 5; n++)' in html
    assert html.index('"Price2", "ราคาขาย 2"') < html.index("ราคาขายอื่น 4–5")
    assert html.index('"Price3", "ราคาขาย 3"') < html.index("ราคาขายอื่น 4–5")
    assert "[4,5].some" in html
    # Copy never carries code / cost, L restarts at 0, duplicate code is checked first.
    assert 'bcode: "", category:' in html and "qtymin: 0, remarks" in html
    assert "readonly tabindex='-1'" in html
    assert "/parts9/api/categories" in html
    assert 'category: (String(p.bcode || "").match(' in html
    assert "pfBcodeExists" not in html  # code is generated + checked on the backend
    # L is editable on create/manage with ไม่สั่งเพิ่ม (L = -1); shared by every host of the form.
    assert "function pfLFieldHtml" in html and "ไม่สั่งเพิ่ม (L = -1)" in html
    assert "function pfReadL" in html and "function pfSetL" in html
    assert 'PF_EDIT_LOCKED = ["Ui", "Vendor"]' in html
    assert "pfReadL(\"mp\")" in html


def test_create_product_from_explorer_saves_extra_numbers(monkeypatch):
    from src.parts9_explorer import writes

    seen = {}

    def fake_create(payload, actor="", allocate_bcode=None):
        seen["payload"] = payload
        seen["alloc"] = allocate_bcode
        return {"bcode": "15000001"}

    monkeypatch.setattr(writes, "create_product", fake_create)
    monkeypatch.setattr(
        "src.parts9_explorer.extra_numbers.replace_extra_numbers",
        lambda code, nums, actor="", client=None: nums,
    )
    out = writes.create_product_from_explorer(
        {"bcode": "HAND1", "category": "15", "pcode": "P1", "extra_numbers": ["A1", " a2 "], "remarks": "x"}
    )
    assert "bcode" not in seen["payload"]  # client-typed code is ignored
    assert seen["payload"]["category"] == "15" and seen["alloc"] is not None
    assert out["extra_numbers"] == ["A1", "a2"]
    assert "extra_numbers" not in seen["payload"]
    assert seen["payload"]["remarks"] == "x"


def test_create_product_from_explorer_rejects_extra_equal_to_pcode(monkeypatch):
    from src.parts9_explorer import writes

    monkeypatch.setattr(writes, "create_product", lambda *a, **k: pytest.fail("must not create"))
    with pytest.raises(writes.ExplorerWriteError) as exc:
        writes.create_product_from_explorer(
            {"category": "15", "pcode": "AB-1", "extra_numbers": ["ab 1"]}
        )
    assert exc.value.code == "duplicate_part_no"


def test_create_product_requires_category(monkeypatch):
    from src.parts9_explorer import writes

    monkeypatch.setattr(writes, "create_product", lambda *a, **k: pytest.fail("must not create"))
    with pytest.raises(writes.ExplorerWriteError) as exc:
        writes.create_product_from_explorer({"descr": "x", "bcode": "15000001"})
    assert exc.value.code == "missing_category"


def test_pick_next_bcode_skips_outlier_and_starts_empty_category():
    from src.parts9_explorer.bcode import normalize_category, pick_next

    assert normalize_category("8") == "08" and normalize_category("x1") == ""
    assert pick_next([15055285, 15055284, 15051990], "15") == 15055286
    # stray 24240000 far above the real sequence must not drag it up
    assert pick_next([24240000, 24050048, 24050047], "24") == 24050049
    assert pick_next([], "13") == 13000001


def test_allocate_bcode_uses_hq_and_syp_and_category_prefix(monkeypatch):
    from contextlib import contextmanager

    from src.hq_receive.guards import HqReceiveError
    from src.parts9_explorer import bcode as mod

    monkeypatch.setattr(mod, "list_categories", lambda: [{"code": "15", "name": "ลูกปืน"}])

    class Res:
        def __init__(self, rows=None, scalar=None):
            self._rows, self._scalar = rows or [], scalar

        def mappings(self):
            return self

        def all(self):
            return self._rows

        def first(self):
            return self._rows[0] if self._rows else None

        def scalar(self):
            return self._scalar

    class Conn:
        def __init__(self, codes):
            self.codes = codes

        def execute(self, sql, params=None):
            s = str(sql)
            if "sp_getapplock" in s:
                return Res(scalar=0)
            if "SELECT TOP 1 1" in s:
                return Res([{"X": 1}] if params["bcode"] in self.codes else [])
            top = sorted((c for c in self.codes if c.startswith(params["pat"][:2])), reverse=True)
            return Res([{"BCODE": c} for c in top])

    hq = Conn({"15055285"})
    syp = Conn({"15055285", "15055286"})  # SYP is ahead of HQ

    @contextmanager
    def peer():
        yield syp

    monkeypatch.setattr(mod, "_peer_conn_ctx", peer)
    assert mod.allocate_bcode(hq, "15") == "15055287"
    assert mod.allocate_bcode(hq, 15).startswith("15")
    with pytest.raises(HqReceiveError) as exc:
        mod.allocate_bcode(hq, "")
    assert exc.value.code == "missing_category"
    with pytest.raises(HqReceiveError) as exc:
        mod.allocate_bcode(hq, "99")
    assert exc.value.code == "bad_category"


def test_create_product_sets_kacc_jourmode_defaults(monkeypatch):
    from src.hq_receive import icmas_create

    captured: dict = {}

    class EmptyResult:
        def mappings(self):
            return self

        def first(self):
            return None

    class FakeConn:
        def execute(self, sql, params=None):
            stmt = str(sql)
            if "INSERT INTO dbo.ICMAS" in stmt:
                captured["sql"] = stmt
                captured["params"] = dict(params or {})
            return EmptyResult()

    class FakeBegin:
        def __enter__(self):
            return FakeConn()

        def __exit__(self, *a):
            return False

    class FakeEngine:
        def begin(self):
            return FakeBegin()

    class Settings:
        write_enabled = True

    monkeypatch.setattr(icmas_create, "get_hq_receive_settings", lambda: Settings())
    monkeypatch.setattr(icmas_create, "writer_engine_for_branch", lambda b: FakeEngine())

    out = icmas_create.create_product(
        {"category": "12", "descr": "ทดสอบสินค้า", "price1": 100},
        allocate_bcode=lambda conn, cat: "12054246",
    )
    assert out["bcode"] == "12054246"
    assert "JOURMODE" in captured["sql"]
    assert "'1', :bcode" in captured["sql"]
    assert "DATEUPDATE" in captured["sql"]
    assert captured["params"]["pcode"] == ""
    assert captured["params"]["mcode"] == ""
    assert captured["params"]["code1"] == ""



# --- จัดการสินค้า: บันทึกตามสาขาที่เลือก (HQ / SYP) -------------------------------------


def test_update_product_writes_to_selected_site(monkeypatch):
    from src.hq_receive import icmas_create as mod
    from src.hq_receive.guards import HqReceiveError

    engines: list[str] = []

    class _Result:
        rowcount = 1

        def mappings(self):
            return self

        def first(self):
            return {"BCODE": "03011941", "DESCR": "x"}

    class _Conn:
        def execute(self, sql, params=None):
            return _Result()

    class _Engine:
        def begin(self):
            from contextlib import contextmanager

            @contextmanager
            def _cm():
                yield _Conn()

            return _cm()

    monkeypatch.setattr(mod, "_require_write", lambda **kw: None)
    monkeypatch.setattr(
        mod, "writer_engine_for_branch", lambda branch: engines.append(branch) or _Engine()
    )
    out = mod.update_product("03011941", {"descr": "x"}, site="syp")
    assert engines == ["syp"] and out["site"] == "SYP"
    mod.update_product("03011941", {"descr": "x"})  # hq-receive keeps its HQ default
    assert engines == ["syp", "hq"]
    with pytest.raises(HqReceiveError) as exc:
        mod.update_product("03011941", {"descr": "x"}, site="")
    assert exc.value.code == "bad_site"
    assert engines == ["syp", "hq"]  # nothing opened for a bad site


def test_explorer_writes_refuse_missing_or_unknown_site(monkeypatch):
    from src.parts9_explorer import writes

    monkeypatch.setattr(writes, "_require_stamp", lambda **kw: None)
    monkeypatch.setattr(
        writes, "update_product", lambda *a, **k: (_ for _ in ()).throw(AssertionError("written"))
    )
    calls = [
        lambda s: writes.update_product_from_explorer("1", {"descr": "x"}, site=s),
        lambda s: writes.update_qtymin_from_explorer("1", 3, site=s),
        lambda s: writes.update_qtyget("1", 3, site=s),
        lambda s: writes.put_in_waiting("1", site=s),
        lambda s: writes.update_waiting_qty(1, 3, site=s),
    ]
    for call in calls:
        for bad in ("", None, "branch9"):
            with pytest.raises(writes.ExplorerWriteError) as exc:
                call(bad)
            assert exc.value.code == "bad_site"


def test_explorer_writes_pass_site_through(monkeypatch):
    from src.parts9_explorer import writes

    seen: dict = {}
    monkeypatch.setattr(
        writes,
        "update_product",
        lambda bcode, fields, actor="", site="hq": seen.setdefault("update", site) and {"bcode": bcode},
    )
    monkeypatch.setattr(
        writes,
        "update_product_qtymin",
        lambda bcode, qtymin, site="hq": seen.setdefault("qtymin", site) and {"bcode": bcode},
    )
    out = writes.update_product_from_explorer("03011941", {"location1": "A-1"}, site="SYP")
    assert seen["update"] == "syp" and out["site"] == "SYP"
    out = writes.update_qtymin_from_explorer("03011941", 4, site="syp")
    assert seen["qtymin"] == "syp" and out["site"] == "SYP"

    engines: list[str] = []

    class _Result:
        rowcount = 1

        def mappings(self):
            return self

        def first(self):
            return {"QTYGET": 1, "QTYMIN": 2, "QTYOH2": 3}

    class _Conn:
        def execute(self, sql, params=None):
            return _Result()

    class _Engine:
        def begin(self):
            from contextlib import contextmanager

            @contextmanager
            def _cm():
                yield _Conn()

            return _cm()

    monkeypatch.setattr(writes, "_require_stamp", lambda **kw: None)
    monkeypatch.setattr(
        writes, "writer_engine_for_branch", lambda branch: engines.append(branch) or _Engine()
    )
    assert writes.update_qtyget("03011941", 5, site="syp")["site"] == "SYP"
    assert engines == ["syp"]


def test_update_qtymin_targets_site_engine(monkeypatch):
    from src.hq_po import stamp

    engines: list[str] = []

    class _Result:
        rowcount = 1

        def mappings(self):
            return self

        def first(self):
            return {"QTYGET": 0, "QTYMIN": 4, "QTYOH2": 1}

    class _Conn:
        def execute(self, sql, params=None):
            return _Result()

    class _Engine:
        def begin(self):
            from contextlib import contextmanager

            @contextmanager
            def _cm():
                yield _Conn()

            return _cm()

    monkeypatch.setattr(
        "src.transfer.writers._engine.writer_engine_for_branch",
        lambda branch: engines.append(branch) or _Engine(),
    )
    monkeypatch.setattr(
        "src.transfer.writers.iclow_low.ensure_hq_low_stock_iclow",
        lambda *_args, **_kwargs: None,
    )
    stamp.update_qtymin("03011941", 4, site="syp")
    stamp.update_qtymin("03011941", 4)
    assert engines == ["syp", "hq"]


def test_api_write_routes_require_site(monkeypatch):
    from app.routers import parts9_explorer as router

    seen: dict = {}
    monkeypatch.setattr(
        router,
        "update_product_from_explorer",
        lambda bcode, fields, site="", actor="": seen.update(fields=fields, site=site) or {"ok": 1},
    )
    monkeypatch.setattr(
        router,
        "_require",
        lambda request: (type("I", (), {"display_name": "t", "line_user_id": "u"})(), None),
    )
    body = router.ProductUpdateBody(site="syp", descr="x")
    assert router.api_update_product(object(), "03011941", body) == {"ok": 1}
    assert seen == {"fields": {"descr": "x"}, "site": "syp"}
    # No site in the body → forwarded empty so the writer refuses it.
    router.api_update_product(object(), "03011941", router.ProductUpdateBody(descr="x"))
    assert seen["site"] == ""


def test_manage_dialog_shows_and_sends_selected_site():
    html = page(user_name="t", site="syp", probes={}, can_see_cost=True)
    assert "function rowSite" in html
    assert "จัดการสินค้า · \"+esc(site.toUpperCase())" in html
    # Every write the manage dialog / order panel makes carries the branch.
    for needle in (
        "body: JSON.stringify({site: site, qtymin: Number(L)})",
        "body: JSON.stringify({site: site, qtymin: Number(newL)})",
        "body: JSON.stringify({site: site, qtyget: Number(G)})",
        "const body = {site: site};",
        "body: JSON.stringify({site: site, qty: Number(($(\"waitQty\")||{}).value)})",
        "const orig = pfValuesForEdit(p);",
        "if (!same(v, orig[k])) body[k] = v;",
        "/parts9/api/product/\"+encodeURIComponent(p.bcode)+\"?site=hq\"",
        "let siteL = p.qtymin;",
        "editNoReorder",
    ):
        assert needle in html, needle


# --- ข้อมูลกลางบันทึกที่ HQ เสมอ, เฉพาะที่เก็บตามสาขาที่เลือก -----------------------------


def _record_updates(monkeypatch, writes, fail_on=None):
    calls: list[tuple[str, dict]] = []

    def fake(bcode, fields, actor="", site="hq"):
        if fail_on == site:
            raise writes.HqReceiveError("sql_error", "boom")
        calls.append((site, dict(fields)))
        return {"bcode": bcode, "location1": fields.get("location1", "")}

    monkeypatch.setattr(writes, "update_product", fake)
    return calls


def test_syp_edit_splits_location_to_syp_and_central_to_hq(monkeypatch):
    from src.parts9_explorer import writes

    calls = _record_updates(monkeypatch, writes)
    out = writes.update_product_from_explorer(
        "03011941", {"descr": "new", "price1": 10, "location1": "S-9"}, site="syp"
    )
    assert calls == [("hq", {"descr": "new", "price1": 10}), ("syp", {"location1": "S-9"})]
    assert out["site"] == "SYP" and out["location1"] == "S-9"


def test_syp_edit_only_location_never_touches_hq(monkeypatch):
    from src.parts9_explorer import writes

    calls = _record_updates(monkeypatch, writes)
    writes.update_product_from_explorer("03011941", {"location1": "S-9"}, site="syp")
    assert calls == [("syp", {"location1": "S-9"})]


def test_syp_edit_central_only_never_touches_syp(monkeypatch):
    from src.parts9_explorer import writes

    calls = _record_updates(monkeypatch, writes)
    writes.update_product_from_explorer("03011941", {"brand": "B"}, site="syp")
    assert calls == [("hq", {"brand": "B"})]


def test_hq_edit_is_one_hq_write(monkeypatch):
    from src.parts9_explorer import writes

    calls = _record_updates(monkeypatch, writes)
    writes.update_product_from_explorer("03011941", {"brand": "B", "location1": "H-1"}, site="hq")
    assert calls == [("hq", {"brand": "B", "location1": "H-1"})]


def test_partial_save_is_reported_when_syp_write_fails(monkeypatch):
    from src.parts9_explorer import writes

    calls = _record_updates(monkeypatch, writes, fail_on="syp")
    with pytest.raises(writes.ExplorerWriteError) as exc:
        writes.update_product_from_explorer(
            "03011941", {"descr": "new", "location1": "S-9"}, site="syp"
        )
    assert calls == [("hq", {"descr": "new"})]
    assert exc.value.extra["partial"] is True
    assert exc.value.extra["saved"] == ["ข้อมูลสินค้า (HQ)"]
    assert exc.value.extra["failed"] == ["ที่เก็บ (SYP)"]
    assert "บางส่วน" in exc.value.message


def test_syp_edit_extras_check_uses_hq_part_numbers(monkeypatch):
    from src.parts9_explorer import writes

    seen: dict = {}
    monkeypatch.setattr(
        writes, "_current_part_numbers", lambda code, site="hq": seen.setdefault("site", site) and ("P", "M")
    )
    monkeypatch.setattr(
        "src.parts9_explorer.extra_numbers.replace_extra_numbers",
        lambda code, nums, actor="", client=None: nums,
    )
    out = writes.update_product_from_explorer("1501", {"extra_numbers": ["A1"]}, site="syp")
    assert seen["site"] == "hq" and out["extra_numbers"] == ["A1"]


class _DeleteProbeConn:
    def __init__(self, *, exists=True, qtyoh2=0.0, tx=None, descr="x"):
        self.exists = exists
        self.qtyoh2 = qtyoh2
        self.tx = tx or {}
        self.descr = descr
        self._sql = ""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self._sql = str(sql)
        upper = self._sql.upper()
        if "FROM DBO.ICMAS" in upper and "COUNT" not in upper:
            if not self.exists:
                return _DeleteProbeResult(None)
            return _DeleteProbeResult(
                {"BCODE": params["bcode"], "QTYOH2": self.qtyoh2, "DESCR": self.descr}
            )
        for table in ("SIDET", "PIDET", "PODET", "ICLOW"):
            if f"FROM DBO.{table}" in upper:
                return _DeleteProbeResult({"N": int(self.tx.get(table.lower(), 0))})
        raise AssertionError(f"unexpected sql: {self._sql}")


class _DeleteProbeResult:
    def __init__(self, row):
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row


class _DeleteWriteConn:
    def __init__(self, *, rowcount=1):
        self.rowcount = rowcount
        self.deleted = False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def begin(self):
        return self

    def execute(self, sql, params=None):
        assert "DELETE FROM DBO.ICMAS" in str(sql).upper()
        self.deleted = True

        class _R:
            rowcount = self.rowcount

        return _R()


def test_probe_product_delete_blocks_stock_and_history(monkeypatch):
    from src.parts9_explorer import writes

    engines = {
        "hq": type("E", (), {"connect": lambda self: _DeleteProbeConn(qtyoh2=2)})(),
        "syp": type("E", (), {"connect": lambda self: _DeleteProbeConn(exists=False)})(),
    }
    monkeypatch.setattr(
        "src.parts9_explorer.db.get_site_engine", lambda site: engines[site]
    )
    out = writes.probe_product_delete("30053286")
    assert out["can_delete"] is False
    assert any("สต็อก" in b for b in out["blockers"])

    engines["hq"] = type(
        "E", (), {"connect": lambda self: _DeleteProbeConn(qtyoh2=0, tx={"sidet": 1})}
    )()
    out = writes.probe_product_delete("30053286")
    assert out["can_delete"] is False
    assert any("ประวัติ" in b for b in out["blockers"])


def test_probe_product_delete_allows_clean_unused_code(monkeypatch):
    from src.parts9_explorer import writes

    engines = {
        "hq": type("E", (), {"connect": lambda self: _DeleteProbeConn(qtyoh2=0)})(),
        "syp": type("E", (), {"connect": lambda self: _DeleteProbeConn(exists=False)})(),
    }
    monkeypatch.setattr(
        "src.parts9_explorer.db.get_site_engine", lambda site: engines[site]
    )
    out = writes.probe_product_delete("30053286")
    assert out["can_delete"] is True
    assert out["blockers"] == []
    assert out["sites"]["hq"]["exists"] is True
    assert out["sites"]["syp"]["exists"] is False


def test_delete_product_from_explorer_removes_clean_code(monkeypatch):
    from src.parts9_explorer import writes

    engines = {
        "hq": type("E", (), {"connect": lambda self: _DeleteProbeConn(qtyoh2=0)})(),
        "syp": type("E", (), {"connect": lambda self: _DeleteProbeConn(exists=False)})(),
    }
    writers = {"hq": _DeleteWriteConn(), "syp": _DeleteWriteConn()}
    monkeypatch.setattr(
        "src.parts9_explorer.db.get_site_engine", lambda site: engines[site]
    )
    monkeypatch.setattr(writes, "writer_engine_for_branch", lambda site: writers[site])
    monkeypatch.setattr(
        writes,
        "_require_product_write",
        lambda **k: None,
    )
    monkeypatch.setattr(
        writes,
        "_cleanup_shared_product_data",
        lambda code, actor="": {"extra_numbers": True, "photos": [], "substitute": False},
    )
    out = writes.delete_product_from_explorer("30053286", actor="admin")
    assert out["ok"] is True
    assert out["deleted_sites"] == ["hq"]
    assert writers["hq"].deleted is True
    assert writers["syp"].deleted is False


def test_delete_product_from_explorer_refuses_when_blocked(monkeypatch):
    from src.parts9_explorer import writes

    monkeypatch.setattr(
        writes,
        "probe_product_delete",
        lambda bcode: {
            "bcode": "30053286",
            "can_delete": False,
            "blockers": ["HQ มีสต็อก 1"],
            "sites": {},
        },
    )
    monkeypatch.setattr(writes, "_require_product_write", lambda **k: None)
    with pytest.raises(writes.ExplorerWriteError) as exc:
        writes.delete_product_from_explorer("30053286")
    assert exc.value.code == "delete_blocked"


# --- รหัสคุม (CODE1) + ขนาด (SIZE1–3) ในฟอร์มกลาง ------------------------------------------


def _run_size_form(script: str) -> dict:
    """Run the central form's CODE1/SIZE functions in node against a minimal element stub."""
    import json
    import shutil
    import subprocess

    from src.parts9_explorer.product_form import PRODUCT_FORM_JS

    node = shutil.which("node")
    assert node, "node is required to check the product form sizes"
    program = """
const els = {};
const $ = (id) => els[id];
const document = {createElement: () => ({})};
const mk = (id) => { els[id] = {value: "", dataset: {}, hidden: true, options: [], textContent: "",
  appendChild(o) { this.options.push(o); }}; };
["Code1", "Sizes"].forEach(k => mk("x"+k));
[1,2,3].forEach(n => ["", "Slot", "Lbl"].forEach(k => mk("xSize"+n+k)));
const shown = () => [1,2,3].filter(n => !$("xSize"+n+"Slot").hidden).map(n => $("xSize"+n+"Lbl").textContent);
const load = (v) => { pfSetCode1("x", v.code1); pfSetSizes("x", v); };
const pick = (c) => { $("xCode1").value = c; pfRenderSizes("x"); };
""" + PRODUCT_FORM_JS + "\nconst out = {};\n" + script + "\nprocess.stdout.write(JSON.stringify(out));"
    return json.loads(subprocess.check_output([node, "-e", program], text=True))


def test_product_form_size_slots_follow_code1():
    out = _run_size_form(
        """
load({}); out.none = shown(); out.box = $("xSizes").hidden;
pick("C"); out.C = shown();
[1,2,3].forEach(n => { $("xSize"+n).value = String(n * 10); });
out.seal = pfReadSizes("x");
pick("O"); out.O = shown(); out.oring = pfReadSizes("x");
pick("N"); out.N = shown();
"""
    )
    assert out["none"] == [] and out["box"] is True
    assert out["C"] == ["ใน", "นอก", "หนา"]
    assert out["seal"] == {"size1": "10", "size2": "20", "size3": "30"}
    # A value typed into a slot the new code does not have is not saved.
    assert out["O"] == ["ใน", "หนา"]
    assert out["oring"] == {"size1": "10", "size2": "20", "size3": ""}
    assert out["N"] == ["SIZE1", "SIZE2", "SIZE3"]


def test_product_form_sends_only_changed_sizes_and_keeps_legacy_slot():
    out = _run_size_form(
        """
load({code1: "O", size1: "44", size2: "", size3: "3.53"});
out.labels = shown(); out.untouched = pfChangedSizes("x");
pick("C"); out.codeOnly = pfChangedSizes("x");
$("xSize1").value = "45"; $("xSize3").value = ""; out.edited = pfChangedSizes("x");
load({code1: "จ", size1: "170"}); out.legacyCode = $("xCode1").value; out.legacy = pfChangedSizes("x");
const v = pfValuesFromProduct({bcode: "25010001", code1: "C", size1: "30", size2: "46", size3: "7"});
load(v); out.copied = pfReadSizes("x");
"""
    )
    # Old O-rings keep the thickness in SIZE3: shown, never silently dropped.
    assert out["labels"] == ["ใน", "หนา", "SIZE3 (ข้อมูลเดิม)"]
    assert out["untouched"] == {} and out["codeOnly"] == {}
    assert out["edited"] == {"size1": "45", "size3": ""}
    assert out["legacyCode"] == "จ" and out["legacy"] == {}
    assert out["copied"] == {"size1": "30", "size2": "46", "size3": "7"}


def test_both_hosts_of_the_form_load_and_save_sizes():
    from src.hq_receive.ui import page as receive_page

    explorer = page(user_name="t", site="hq", probes={}, can_see_cost=True)
    receive = receive_page(user_name="t", write_enabled=True)
    assert 'Object.assign(body, pfChangedSizes("mp"));' in explorer
    assert "Object.assign(body, pfChangedSizes('ep'));" in receive
    for html in (explorer, receive):
        assert "__PF_" not in html
        # Edit values (host page) and copy values (shared form).
        assert html.count("size1: p.size1, size2: p.size2, size3: p.size3") == 2


def _icmas_writer(monkeypatch):
    from contextlib import contextmanager

    from src.hq_receive import icmas_create

    writes_seen: list[tuple[str, dict]] = []

    class _Result:
        rowcount = 1

        def __init__(self, row):
            self.row = row

        def mappings(self):
            return self

        def first(self):
            return self.row

    class _Conn:
        def execute(self, sql, params=None):
            stmt = str(sql)
            if "INSERT INTO" in stmt or "UPDATE dbo.ICMAS" in stmt:
                writes_seen.append((stmt, dict(params)))
            is_read_back = "SIZE1" in stmt and "SELECT" in stmt
            return _Result({"BCODE": "25010001", "SIZE1": "35 "} if is_read_back else None)

    class _Engine:
        @contextmanager
        def begin(self):
            yield _Conn()

    monkeypatch.setattr(icmas_create, "_require_write", lambda **kw: None)
    monkeypatch.setattr(icmas_create, "writer_engine_for_branch", lambda b: _Engine())
    return icmas_create, writes_seen


def test_icmas_create_and_update_write_size_columns(monkeypatch):
    from src.hq_receive.guards import HqReceiveError

    mod, seen = _icmas_writer(monkeypatch)
    out = mod.create_product(
        {"category": "25", "descr": "โอริง", "code1": "O", "size1": " 35 ", "size2": "3"},
        allocate_bcode=lambda conn, cat: "25010001",
    )
    sql, params = seen.pop()
    assert ":code1, '', 'K', :size1, :size2, :size3" in sql
    assert (params["size1"], params["size2"], params["size3"]) == ("35", "3", "")
    assert out["size1"] == "35"

    out = mod.update_product("25010001", {"size1": "35", "size3": ""})
    sql, params = seen.pop()
    assert "SET SIZE1 = :size1, SIZE3 = :size3" in sql and "SIZE2 =" not in sql
    assert params["size1"] == "35" and params["size3"] == ""
    assert out["size1"] == "35"

    mod.update_product("25010001", {"code1": "O"})
    assert "SIZE" not in seen.pop()[0]

    with pytest.raises(HqReceiveError) as exc:
        mod.update_product("25010001", {"size1": "123456"})
    assert exc.value.code == "size_too_long" and seen == []


def test_size_fields_pass_both_apis_and_go_to_hq(monkeypatch):
    from app.routers import hq_receive, parts9_explorer
    from src.parts9_explorer import writes

    for router in (parts9_explorer, hq_receive):
        assert router.ProductCreateBody(size1="30", size3="7").model_dump()["size3"] == "7"
        assert router.ProductUpdateBody(size2="46").model_dump(exclude_unset=True) == {"size2": "46"}
    calls = _record_updates(monkeypatch, writes)
    writes.update_product_from_explorer("25010001", {"size1": "30"}, site="syp")
    assert calls == [("hq", {"size1": "30"})]


def test_saved_code1_sizes_are_found_by_code_size_search():
    """What the form saves for a code is exactly what รหัส+ขนาด compares against."""
    from src.parts9_explorer.query import SIZE_LABELS, parse_code_size_query

    for code, labels in SIZE_LABELS.items():
        saved = {f"size{i}": f"{i}5.5" for i, label in enumerate(labels, start=1) if label}
        query = " ".join([code] + [f"{labels[int(k[-1]) - 1]} {v}" for k, v in saved.items()])
        parsed = parse_code_size_query(query)
        assert parsed.code1 == code
        assert {k: getattr(parsed, k) for k in saved} == saved, query


@pytest.fixture
def icmas_search(monkeypatch):
    """Run search_products for real against an in-memory ICMAS (T-SQL → SQLite)."""
    import re

    from sqlalchemy import create_engine, event
    from sqlalchemy.pool import StaticPool

    from src.parts9_explorer import extra_numbers, search

    engine = create_engine("sqlite://", poolclass=StaticPool)

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def _to_sqlite(conn, cursor, stmt, params, context, executemany):
        stmt = re.sub(r"CONVERT\(n?varchar\(\d+\), ", "(", stmt)
        stmt = re.sub(r"\bTOP \d+ ", "", stmt).replace("N'", "'").replace("dbo.", "")
        return stmt, params

    cols = sorted(set(re.findall(r"\b[A-Z][A-Z0-9]+\b", search.PRODUCT_COLS))
                  - {"LTRIM", "RTRIM", "COALESCE", "CONVERT", "UPPER", "AS"})
    rows = [
        # bcode, code1, size1, size2, size3
        ("O-SIZE2", "O", "44", "3.5", None),
        ("O-SIZE3", "O", "44", None, "3.5"),
        ("O-BLANK", "O", "44", "  ", "3.5 "),
        ("O-ZERO", "O", "44", "0", "3.5"),
        ("O-BOTH", "O", "44", "54", "3.5"),
        ("O-OTHER", "O", "44", None, "2"),
        ("C-SIZE2", "C", "44", "3.5", "7"),
        ("C-SIZE3", "C", "44", None, "3.5"),
        ("I-SIZE3", "I", "44", "", "3.5"),
    ]
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE ICMAS ({', '.join(cols)})")
        conn.exec_driver_sql(
            "INSERT INTO ICMAS (BCODE, CODE1, SIZE1, SIZE2, SIZE3) VALUES (?, ?, ?, ?, ?)", rows
        )
    monkeypatch.setattr(search, "get_site_engine", lambda site: engine)
    monkeypatch.setattr(search, "_enrich_with_peer_location", lambda products, **kw: products)
    monkeypatch.setattr(extra_numbers, "search_bcodes_safe", lambda term: [])

    def run(query, mode=None, site="hq"):
        products, err = search.search_products(
            query, site=site, mode=mode, shop_only=False, include_skip=True
        )
        assert err is None
        return {p["bcode"] for p in products}

    return run


@pytest.mark.parametrize("site", ["hq", "syp"])
@pytest.mark.parametrize(
    ("query", "mode"),
    [
        ("O ใน 44 หนา 3.5", "code_size"),
        ("O หนา 3.5", "code_size"),
        ("โอริง 44x3.5", "code_size"),
        ("โอริง 44 3.5", None),
        ("O 44 3.5", None),
    ],
)
def test_oring_thickness_uses_size2_then_size3(icmas_search, query, mode, site):
    # O-BOTH: SIZE2 is filled, so its SIZE3 is not treated as the thickness.
    assert icmas_search(query, mode, site) == {"O-SIZE2", "O-SIZE3", "O-BLANK", "O-ZERO"}


def test_oring_other_searches_keep_literal_slots(icmas_search):
    assert icmas_search("O ใน 44 หนา 54", "code_size") == {"O-BOTH"}
    assert icmas_search("O 44x54x3.5", "code_size") == {"O-BOTH"}
    assert icmas_search("โอริง 44 54 3.5") == {"O-BOTH"}
    assert len(icmas_search("O ใน 44", "code_size")) == 6


@pytest.mark.parametrize("mode", ["code_size", None])
def test_size3_fallback_is_oring_only(icmas_search, mode):
    assert icmas_search("C 44 3.5", mode) == {"C-SIZE2"}
    assert icmas_search("I 44 3.5", mode) == set()
