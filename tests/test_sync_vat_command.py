from src.handlers.job import is_job_request, is_sync_vat_request
from src.jobs.tasks import enqueue_sync_vat_jobs


def test_sync_vat_aliases_en_and_thai():
    for text in (
        "sync vat",
        "sync-vat",
        "Sync VAT",
        "update vat",
        "vat sync",
        "อัปเดตรายงานภาษี",
        "อัพเดตรายงานภาษี",
        "อัปเดทรายงานภาษี",
        "ซิงค์รายงานภาษี",
        "syncvat",
    ):
        assert is_sync_vat_request(text), text
        assert is_job_request(text), text


def test_sync_vat_does_not_match_unrelated_text():
    for text in (
        "sync",
        "vat",
        "รายงานภาษี",
        "sync po related",
        "run hq raw",
        "อัปเดตpo",
    ):
        assert not is_sync_vat_request(text), text


def test_enqueue_sync_vat_uses_live_hq_worker(monkeypatch):
    captured = {}

    monkeypatch.setattr(
        "src.jobs.tasks.pick_hq_worker",
        lambda engine, allowed_workers=None: "HQ-UBUNTU-SERVER",
    )

    def fake_enqueue(**kwargs):
        captured.update(kwargs)
        return {"id": 9, **kwargs}

    monkeypatch.setattr("src.jobs.tasks.enqueue_job", fake_enqueue)
    monkeypatch.setattr("src.jobs.tasks.uuid4", lambda: "batch-vat")

    jobs = enqueue_sync_vat_jobs(object(), requested_by="user-1", source="web")
    assert len(jobs) == 1
    assert captured["job_type"] == "sync_vat"
    assert captured["worker_name"] == "HQ-UBUNTU-SERVER"
    assert captured["payload"]["task"] == "sync_vat"
    assert captured["payload"]["site"] == "HQ"
    assert captured["source"] == "web"


def test_enqueue_sync_vat_skips_when_hq_offline(monkeypatch):
    monkeypatch.setattr(
        "src.jobs.tasks.pick_hq_worker",
        lambda engine, allowed_workers=None: None,
    )
    assert enqueue_sync_vat_jobs(object()) == []
