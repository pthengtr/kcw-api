"""Support-worker LINE rich-menu deploy helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.support import rich_menu_deploy as rmd


def test_is_rich_menu_request_matches_title_and_body():
    assert rmd.is_rich_menu_request(
        {"title": "เพิ่ม Rich Menu ด้านล่างห้องแชท LINE", "body": ""}
    )
    assert rmd.is_rich_menu_request(
        {"title": "LINE bot", "body": "Please update the richmenu tiles"}
    )
    assert rmd.is_rich_menu_request(
        {"title": "เมนู", "body": "อยากได้เมนูด้านล่างห้องแชท"}
    )
    assert not rmd.is_rich_menu_request(
        {"title": "ปรับข้อความคืนเงินเบิก", "body": "ให้กระชับขึ้น"}
    )


def test_should_deploy_requires_kcw_api(monkeypatch):
    monkeypatch.setattr(rmd, "is_rich_menu_request", lambda _t: True)
    monkeypatch.setattr(rmd, "worktree_touches_rich_menu", lambda _c: False)
    ticket = {"target_source": "kcw-v2", "title": "Rich Menu"}
    assert rmd.should_deploy_rich_menu(ticket, Path("/tmp")) is False
    ticket["target_source"] = "kcw-api"
    assert rmd.should_deploy_rich_menu(ticket, Path("/tmp")) is True


def test_should_deploy_when_files_touched(monkeypatch):
    monkeypatch.setattr(rmd, "is_rich_menu_request", lambda _t: False)
    monkeypatch.setattr(rmd, "worktree_touches_rich_menu", lambda _c: True)
    ticket = {"target_source": "kcw-api", "title": "unrelated"}
    assert rmd.should_deploy_rich_menu(ticket, Path("/tmp")) is True


def test_worktree_touches_rich_menu(tmp_path, monkeypatch):
    def fake_run(args, *, cwd, check=True, env=None):
        out = (
            "scripts/line_rich_menu/menu_spec.json\n"
            "src/handlers/services_menu.py\n"
        )
        return MagicMock(returncode=0, stdout=out, stderr="")

    monkeypatch.setattr(rmd, "_run", fake_run)
    assert rmd.worktree_touches_rich_menu(tmp_path) is True

    def fake_run_other(args, *, cwd, check=True, env=None):
        return MagicMock(
            returncode=0,
            stdout="src/handlers/services_menu.py\n",
            stderr="",
        )

    monkeypatch.setattr(rmd, "_run", fake_run_other)
    assert rmd.worktree_touches_rich_menu(tmp_path) is False


def test_resolve_bot_v2_token_prefers_override(monkeypatch):
    monkeypatch.setattr(rmd, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setenv("SUPPORT_RICH_MENU_ACCESS_TOKEN", "override-token")
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN_2", "secondary-token")
    assert rmd.resolve_bot_v2_token() == "override-token"


def test_resolve_bot_v2_token_uses_secondary(monkeypatch):
    monkeypatch.setattr(rmd, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("SUPPORT_RICH_MENU_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN_2", "secondary-token")
    assert rmd.resolve_bot_v2_token() == "secondary-token"


def test_resolve_bot_v2_token_missing(monkeypatch):
    monkeypatch.setattr(rmd, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("SUPPORT_RICH_MENU_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("LINE_CHANNEL_ACCESS_TOKEN_2", raising=False)
    with pytest.raises(RuntimeError, match="LINE_CHANNEL_ACCESS_TOKEN_2"):
        rmd.resolve_bot_v2_token()


def test_deploy_rich_menu_for_ticket_uses_worktree(tmp_path, monkeypatch):
    monkeypatch.setattr(rmd, "resolve_bot_v2_token", lambda: "tok")
    seen: dict = {}

    def fake_deploy(*, token, repo_root, keep_old=False, spec_path=None, image_path=None):
        seen["token"] = token
        seen["repo_root"] = repo_root
        seen["keep_old"] = keep_old
        return "richmenu-abc"

    monkeypatch.setattr(rmd, "deploy_default_rich_menu", fake_deploy)
    out = rmd.deploy_rich_menu_for_ticket(tmp_path, {"id": "t-1"})
    assert out["rich_menu_id"] == "richmenu-abc"
    assert out["channel"] == "bot_v2"
    assert seen["token"] == "tok"
    assert seen["repo_root"] == tmp_path
    assert seen["keep_old"] is False


def test_process_code_ticket_deploys_after_merge(monkeypatch):
    from src.support import worker

    calls: list[str] = []
    engine = MagicMock()
    ticket = {
        "id": "9e6b5842-2a36-4f41-b827-546e63363bd1",
        "target_source": "kcw-api",
        "target_id": "line-bot",
        "target_label": "LINE",
        "kind": "improvement",
        "title": "เพิ่ม Rich Menu ด้านล่างห้องแชท LINE",
        "body": "ต้องการ rich menu",
    }
    work = Path("/tmp/fake-worktree")

    monkeypatch.setattr(worker, "latest_reopen_comment", lambda *_a, **_k: None)
    monkeypatch.setattr(worker, "build_agent_prompt", lambda *_a, **_k: "prompt")
    monkeypatch.setattr(
        worker, "prepare_worktree", lambda *_a, **_k: (work, "support/x")
    )
    monkeypatch.setattr(worker, "run_local_agent", lambda **_k: "done")
    monkeypatch.setattr(worker, "has_changes", lambda _w: True)
    monkeypatch.setattr(worker, "commit_all", lambda *_a, **_k: None)
    monkeypatch.setattr(worker, "verify_before_merge", lambda *_a, **_k: None)
    monkeypatch.setattr(
        worker, "push_and_pr_merge", lambda *_a, **_k: ("https://pr/1", "abc123")
    )
    monkeypatch.setattr(worker, "should_deploy_rich_menu", lambda *_a, **_k: True)

    def fake_deploy(cwd, ticket_arg):
        calls.append("deploy")
        assert cwd == work
        assert ticket_arg["id"] == ticket["id"]
        return {"rich_menu_id": "richmenu-xyz", "channel": "bot_v2"}

    monkeypatch.setattr(worker, "deploy_rich_menu_for_ticket", fake_deploy)
    monkeypatch.setattr(worker, "add_event", lambda *_a, **_k: calls.append("event"))
    monkeypatch.setattr(
        worker, "mark_waiting", lambda *_a, **_k: calls.append("waiting")
    )

    class FakeRun:
        stdout = "1"

    monkeypatch.setattr(
        "src.support.git_pr._run",
        lambda *_a, **_k: FakeRun(),
    )

    worker.process_code_ticket(engine, ticket, local_files=[])
    assert "waiting" in calls
    assert "deploy" in calls
    assert calls.index("waiting") < calls.index("deploy")
