from __future__ import annotations

from unittest.mock import patch

import pytest

from src.hq_receive import db_v2, storage, transport
from src.hq_receive.guards import HqReceiveError


@pytest.fixture(autouse=True)
def _mem(monkeypatch):
    db_v2._MEMORY_ROUNDS.clear()
    db_v2._MEMORY_ROUND_PHOTOS.clear()
    db_v2._MEMORY_ROUND_EVENTS.clear()
    uploads: list[str] = []

    def fake_upload(path, data, *, content_type="image/jpeg"):
        uploads.append(path)
        return path

    with patch.object(db_v2, "_use_memory", return_value=True), \
            patch.object(storage, "upload_bytes", side_effect=fake_upload), \
            patch.object(storage, "signed_url", side_effect=lambda p, *a, **k: "https://x/" + p), \
            patch.object(storage, "delete_paths", side_effect=lambda p: p):
        yield uploads


def _photo(n=b"a"):
    return (n * 10, "image/jpeg", "p.jpg")


def _receive(token="tok-12345678", **kw):
    args = dict(actor="Tester", actor_id="U1", client_token=token, box_count=3, note="n", photos=[_photo()])
    args.update(kw)
    return transport.receive_round(**args)


def test_receive_requires_photo_and_boxes():
    with pytest.raises(HqReceiveError) as e:
        _receive(photos=[])
    assert e.value.code == "photo_required"
    with pytest.raises(HqReceiveError) as e:
        _receive(box_count="")
    assert e.value.code == "invalid_quantity"
    assert db_v2.list_transport_rounds() == []  # nothing created on failure


def test_receive_creates_round_with_photos_and_history():
    r = _receive(photos=[_photo(b"a"), _photo(b"b")])
    assert r["status"] == "received" and r["photo_count"] == 2 and r["box_count"] == 3
    assert r["photos"][0]["url"].startswith("https://x/")
    assert [e["action"] for e in r["events"]] == ["create"]
    lst = transport.list_rounds()["rounds"]
    assert len(lst) == 1 and lst[0]["photo_count"] == 2


def test_receive_is_idempotent_per_token():
    a = _receive()
    b = _receive()
    assert a["round_id"] == b["round_id"] and b["duplicate"] is True
    assert len(transport.list_rounds()["rounds"]) == 1
    assert len(db_v2._MEMORY_ROUND_PHOTOS) == 1


def test_failed_save_leaves_no_round_and_retry_works():
    with patch.object(db_v2, "insert_transport_photos_strict", side_effect=HqReceiveError("db_failed", "x")):
        with pytest.raises(HqReceiveError):
            _receive()
    assert transport.list_rounds()["rounds"] == []
    ok = _receive()  # same token, same photos
    assert ok["photo_count"] == 1 and ok["duplicate"] is False


def test_storage_failure_creates_nothing():
    with patch.object(storage, "upload_bytes", side_effect=HqReceiveError("storage_failed", "x")):
        with pytest.raises(HqReceiveError):
            _receive()
    assert transport.list_rounds()["rounds"] == []


def test_edit_add_photo_cancel_record_history():
    rid = _receive()["round_id"]
    r = transport.update_round(rid, actor="Boss", changes={"box_count": 5, "note": "แก้"})
    assert r["box_count"] == 5 and r["note"] == "แก้"
    # no-op edit adds no event
    transport.update_round(rid, actor="Boss", changes={"box_count": 5})
    r = transport.add_photos(rid, photos=[_photo(b"z")], actor="Boss")
    assert r["photo_count"] == 2
    assert transport.add_photos(rid, photos=[_photo(b"z")], actor="Boss")["photo_count"] == 2
    r = transport.cancel_round(rid, actor="Boss", reason="ซ้ำ")
    assert r["status"] == "cancelled" and r["cancel_reason"] == "ซ้ำ"
    assert [e["action"] for e in r["events"]] == ["create", "edit", "add_photos", "cancel"]
    with pytest.raises(HqReceiveError):
        transport.update_round(rid, actor="Boss", changes={"note": "x"})
    with pytest.raises(HqReceiveError):
        transport.add_photos(rid, photos=[_photo(b"q")])


def test_api_multipart_receive_edit_cancel(monkeypatch):
    from fastapi.testclient import TestClient

    from app.hq_receive_app import app
    from src.hq_receive.config import HqReceiveSettings
    from src.stock_check.auth import mint_access_token

    secret = "test-secret-for-hq-transport-32b!"
    settings = HqReceiveSettings(hq_receive_enabled=True, hq_receive_token_secret=secret)
    monkeypatch.setattr("app.routers.hq_receive._settings", lambda: settings)
    monkeypatch.setattr("app.routers.hq_receive._client_ip", lambda req: "203.0.113.10")
    token = mint_access_token(secret=secret, line_user_id="U123", display_name="Staff1", branch="HQ",
                              ttl_seconds=3600, app="kcw-hq-receive")
    c = TestClient(app)
    with patch("src.staff_shell.access_log.log_service_access"):
        page = c.get(f"/hq-transport/?t={token}")
    assert page.status_code == 200
    assert 'id="boxes"' in page.text and "จำนวนที่รับ" in page.text
    assert "จำนวนกล่อง" not in page.text and "เพิ่มหน่วย" not in page.text

    # no photo → rejected, nothing created
    r = c.post("/hq-transport/api/rounds", data={"client_token": "tok-abcdef12", "box_count": "2"})
    assert r.status_code == 400 and r.json()["error"] == "photo_required"
    assert c.get("/hq-transport/api/rounds").json()["count"] == 0

    files = [("files", ("a.jpg", b"x" * 20, "image/jpeg")), ("files", ("b.jpg", b"y" * 20, "image/jpeg"))]
    r = c.post("/hq-transport/api/rounds", data={"client_token": "tok-abcdef12", "box_count": "2", "note": "hi"},
               files=files)
    assert r.status_code == 200 and r.json()["photo_count"] == 2
    rid = r.json()["round_id"]
    assert c.get("/hq-transport/api/rounds").json()["rounds"][0]["photo_count"] == 2

    r = c.patch(f"/hq-transport/api/rounds/{rid}", json={"box_count": "4"})
    assert r.status_code == 200 and r.json()["box_count"] == 4
    r = c.post(f"/hq-transport/api/rounds/{rid}/photos", files=[("files", ("c.jpg", b"z" * 20, "image/jpeg"))])
    assert r.status_code == 200 and r.json()["photo_count"] == 3
    r = c.post(f"/hq-transport/api/rounds/{rid}/cancel", json={"reason": "dup"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"


def test_recent_senders_distinct_and_optional():
    _receive(token="tok-aaaaaaaa", note="Kerry", photos=[_photo(b"a")])
    _receive(token="tok-bbbbbbbb", note="  ", photos=[_photo(b"b")])  # sender is optional
    _receive(token="tok-cccccccc", note="kerry", photos=[_photo(b"c")])
    _receive(token="tok-dddddddd", note="บริษัท ก", photos=[_photo(b"d")])
    senders = transport.recent_senders()["senders"]
    assert len(senders) == 2 and {s.casefold() for s in senders} == {"kerry", "บริษัท ก"}


def test_hundred_photos_per_round_in_batches():
    assert transport.MAX_PHOTOS == 100
    first = _receive(photos=[_photo(b"p%03d" % i) for i in range(8)])
    rid = first["round_id"]
    for start in range(8, 100, 8):
        r = transport.add_photos(rid, photos=[_photo(b"p%03d" % i) for i in range(start, min(start + 8, 100))])
    assert r["photo_count"] == 100
    # a retried batch of already-attached photos is not counted against the limit
    assert transport.add_photos(rid, photos=[_photo(b"p000")])["photo_count"] == 100
    with pytest.raises(HqReceiveError) as e:
        transport.add_photos(rid, photos=[_photo(b"extra")])
    assert e.value.code == "too_many_photos"
    with pytest.raises(HqReceiveError):
        _receive(token="tok-too-many", photos=[_photo(b"x%03d" % i) for i in range(101)])


def test_multi_unit_receive_edit_and_totals():
    qty = [{"unit": "ถัง", "qty": 100}, {"unit": "กล่อง", "qty": "2"}, {"unit": "ถัง", "qty": 5}]
    r = _receive(box_count=None, quantities=qty)
    assert r["quantities"] == [{"unit": "ถัง", "qty": 105}, {"unit": "กล่อง", "qty": 2}]
    assert r["box_count"] == 2
    rid = r["round_id"]
    r = transport.update_round(rid, actor="Boss", changes={"quantities": [{"unit": "ลูก", "qty": 10}]})
    assert r["quantities"] == [{"unit": "ลูก", "qty": 10}] and r["box_count"] is None
    ev = r["events"][-1]
    assert ev["action"] == "edit" and ev["changes"]["quantities"]["from"][0]["unit"] == "ถัง"
    _receive(token="tok-87654321", box_count=4)
    dead = _receive(token="tok-cancel-01", quantities=[{"unit": "แพ็ค", "qty": 9}])
    transport.cancel_round(dead["round_id"], actor="Boss")
    assert transport.list_rounds()["totals"] == [{"unit": "กล่อง", "qty": 4}, {"unit": "ลูก", "qty": 10}]
    for bad in ([{"unit": "คัน", "qty": 1}], [{"unit": "ถัง", "qty": 0}], []):
        with pytest.raises(HqReceiveError):
            _receive(token="tok-bad-00001", quantities=bad)


def test_legacy_box_count_row_reads_as_boxes():
    rid = "11111111-1111-1111-1111-111111111111"
    db_v2.insert_transport_round_strict({"round_id": rid, "box_count": 7, "note": "old", "status": "received",
                                         "received_at": "2026-01-01T00:00:00+00:00"})
    r = transport.get_round(rid)
    assert r["quantities"] == [{"unit": "กล่อง", "qty": 7}]
    assert transport.list_rounds()["totals"] == [{"unit": "กล่อง", "qty": 7}]
    # legacy PATCH {box_count} keeps working and keeps history
    r = transport.update_round(rid, actor="Boss", changes={"box_count": 9})
    assert r["box_count"] == 9 and r["quantities"] == [{"unit": "กล่อง", "qty": 9}]
    assert r["events"][-1]["changes"]["quantities"]["from"] == [{"unit": "กล่อง", "qty": 7}]
