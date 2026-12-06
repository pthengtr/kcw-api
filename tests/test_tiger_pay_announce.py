from unittest.mock import MagicMock, patch

import pytest

from src.tiger_pay.announce_tts import (
    _edge_voice_chain,
    cloud_qr_success_phrase,
    format_amount_for_speech,
    primary_edge_voice,
    thai_number_words,
)
from src.tiger_pay.announce_worker import run_once
from src.tiger_pay import cloud_qr_repos


def test_format_amount_for_speech_strips_whole_baht():
    # Bare digits are never spoken: the cashbox TTS reads "1100" as digit
    # chunks ("eleven ten"), so amounts are spelled out in Thai words and
    # already carry their บาท/สตางค์ unit.
    assert format_amount_for_speech(100) == "หนึ่งร้อยบาท"
    assert format_amount_for_speech(100.0) == "หนึ่งร้อยบาท"
    assert format_amount_for_speech("250.00") == "สองร้อยห้าสิบบาท"
    assert format_amount_for_speech(99.5) == "เก้าสิบเก้าบาทห้าสิบสตางค์"


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (0, "ศูนย์บาท"),
        (1, "หนึ่งบาท"),
        (10, "สิบบาท"),
        (11, "สิบเอ็ดบาท"),
        (20, "ยี่สิบบาท"),
        (21, "ยี่สิบเอ็ดบาท"),
        (80, "แปดสิบบาท"),
        (101, "หนึ่งร้อยหนึ่งบาท"),
        (111, "หนึ่งร้อยสิบเอ็ดบาท"),
        (1100, "หนึ่งพันหนึ่งร้อยบาท"),
        (10000, "หนึ่งหมื่นบาท"),
        (11000, "หนึ่งหมื่นหนึ่งพันบาท"),
        (100000, "หนึ่งแสนบาท"),
        (1000000, "หนึ่งล้านบาท"),
        (1100000, "หนึ่งล้านหนึ่งแสนบาท"),
        (0.5, "ห้าสิบสตางค์"),
        (99.99, "เก้าสิบเก้าบาทเก้าสิบเก้าสตางค์"),
    ],
)
def test_format_amount_for_speech_spells_thai_words(amount, expected):
    spoken = format_amount_for_speech(amount)
    assert spoken == expected
    assert not any(ch.isdigit() for ch in spoken)


def test_thai_number_words_edge_cases():
    assert thai_number_words(201) == "สองร้อยหนึ่ง"
    assert thai_number_words(2000) == "สองพัน"
    assert thai_number_words(999999) == "เก้าแสนเก้าหมื่นเก้าพันเก้าร้อยเก้าสิบเก้า"
    assert thai_number_words(1000001) == "หนึ่งล้านหนึ่ง"


def test_format_amount_for_speech_empty_and_invalid():
    assert format_amount_for_speech("") == ""
    assert format_amount_for_speech(None) == ""
    assert format_amount_for_speech("abc") == "abc"


def test_cloud_qr_success_phrase_prefers_paid_amount():
    phrase = cloud_qr_success_phrase(
        {"amount": 100, "paid_amount": 120.0, "pos_bill_number": "B1"}
    )
    assert phrase == "ชำระเงินผ่าน QR สำเร็จ จำนวน หนึ่งร้อยยี่สิบบาท"
    assert "120" not in phrase


def test_claim_next_cloud_qr_announce_sql_and_params():
    engine = MagicMock()
    conn = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    engine.begin.return_value.__exit__.return_value = None
    row = MagicMock()
    row._mapping = {
        "id": "cloudqr001",
        "pos_bill_id": "bill-1",
        "pos_bill_number": "B1",
        "amount": 50,
        "paid_amount": 50,
        "status": "C",
        "announced_at": "2026-11-27T06:00:00+00:00",
        "announced_by": "till-pc",
    }
    conn.execute.return_value.first.return_value = row

    claimed = cloud_qr_repos.claim_next_cloud_qr_announce(
        engine, worker_id="till-pc", lookback_hours=12
    )
    assert claimed is not None
    assert claimed["id"] == "cloudqr001"
    assert claimed["announced_by"] == "till-pc"
    args = conn.execute.call_args
    sql_text = str(args.args[0])
    assert "announced_at is null" in sql_text
    assert "for update skip locked" in sql_text.lower()
    assert args.args[1]["worker_id"] == "till-pc"
    assert args.args[1]["lookback_hours"] == 12.0


def test_run_once_speaks_claimed_row():
    engine = MagicMock()
    row = {
        "id": "cloudqr001",
        "pos_bill_number": "B1",
        "amount": 80,
        "paid_amount": 80,
        "status": "C",
    }
    with (
        patch(
            "src.tiger_pay.announce_worker.cloud_qr_repos.claim_next_cloud_qr_announce",
            return_value=row,
        ) as claim,
        patch("src.tiger_pay.announce_worker.speak_thai") as speak,
        patch(
            "src.tiger_pay.announce_worker.cloud_qr_repos.clear_cloud_qr_announce"
        ) as clear,
    ):
        assert run_once(
            engine, worker_id="w1", lookback_hours=24, dry_run=False
        ) is True
        claim.assert_called_once()
        speak.assert_called_once()
        clear.assert_not_called()
        assert "แปดสิบ" in speak.call_args.args[0]
        assert "80" not in speak.call_args.args[0]
        assert speak.call_args.kwargs["dry_run"] is False


def test_run_once_clears_lease_when_tts_fails():
    engine = MagicMock()
    row = {
        "id": "cloudqr001",
        "pos_bill_number": "B1",
        "amount": 80,
        "paid_amount": 80,
        "status": "C",
    }
    with (
        patch(
            "src.tiger_pay.announce_worker.cloud_qr_repos.claim_next_cloud_qr_announce",
            return_value=row,
        ),
        patch(
            "src.tiger_pay.announce_worker.speak_thai",
            side_effect=RuntimeError("tts boom"),
        ),
        patch(
            "src.tiger_pay.announce_worker.cloud_qr_repos.clear_cloud_qr_announce"
        ) as clear,
    ):
        try:
            run_once(engine, worker_id="w1", lookback_hours=24, dry_run=False)
            assert False, "expected RuntimeError"
        except RuntimeError:
            pass
        clear.assert_called_once_with(engine, "cloudqr001")


def test_run_once_idle_when_nothing_to_claim():
    engine = MagicMock()
    with (
        patch(
            "src.tiger_pay.announce_worker.cloud_qr_repos.claim_next_cloud_qr_announce",
            return_value=None,
        ),
        patch("src.tiger_pay.announce_worker.speak_thai") as speak,
    ):
        assert run_once(
            engine, worker_id="w1", lookback_hours=24, dry_run=True
        ) is False
        speak.assert_not_called()


def test_edge_voice_chain_prefers_premwadee(monkeypatch):
    monkeypatch.delenv("ANNOUNCE_EDGE_VOICE", raising=False)
    monkeypatch.delenv("ANNOUNCE_EDGE_VOICE_FALLBACK", raising=False)
    assert primary_edge_voice() == "th-TH-PremwadeeNeural"
    assert _edge_voice_chain() == [
        "th-TH-PremwadeeNeural",
        "th-TH-NiwatNeural",
    ]


def test_fetch_hq_tts_mp3_requires_url_and_token(monkeypatch):
    from src.tiger_pay import announce_tts

    monkeypatch.delenv("ANNOUNCE_TTS_URL", raising=False)
    monkeypatch.delenv("ANNOUNCE_TTS_TOKEN", raising=False)
    assert announce_tts._fetch_hq_tts_mp3("hello") is None

    monkeypatch.setenv("ANNOUNCE_TTS_URL", "http://192.168.1.2:8000/companion/internal/announce-tts")
    monkeypatch.setenv("ANNOUNCE_TTS_TOKEN", "secret")

    class _Resp:
        def read(self):
            return b"ID3fake"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with patch("urllib.request.urlopen", return_value=_Resp()) as opener:
        data = announce_tts._fetch_hq_tts_mp3("ชำระเงินผ่าน QR สำเร็จ")
    assert data == b"ID3fake"
    req = opener.call_args.args[0]
    assert req.get_method() == "POST"
    assert req.get_header("Authorization") == "Bearer secret"
