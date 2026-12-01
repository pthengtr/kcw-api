"""Unit tests for support worker reclaim helpers."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.support import worker


def test_stale_running_minutes_above_agent_timeout():
    assert worker.STALE_RUNNING_MINUTES >= 45.0


def test_requeue_running_ticket_updates_and_logs_event():
    conn = MagicMock()
    result = MagicMock()
    result.mappings.return_value.first.return_value = {"id": "t1"}
    conn.execute.return_value = result
    begin = MagicMock()
    begin.__enter__.return_value = conn
    begin.__exit__.return_value = None
    engine = MagicMock()
    engine.begin.return_value = begin

    assert worker.requeue_running_ticket(engine, "t1", reason="sigterm") is True
    assert conn.execute.call_count == 2
    first_sql = str(conn.execute.call_args_list[0].args[0])
    assert "status = 'pending'" in first_sql
    assert "status = 'running'" in first_sql
    second_params = conn.execute.call_args_list[1].args[1]
    assert second_params["id"] == "t1"
    event_sql = str(conn.execute.call_args_list[1].args[0])
    assert "requeued" in event_sql


def test_requeue_running_ticket_noop_when_not_running():
    conn = MagicMock()
    result = MagicMock()
    result.mappings.return_value.first.return_value = None
    conn.execute.return_value = result
    begin = MagicMock()
    begin.__enter__.return_value = conn
    begin.__exit__.return_value = None
    engine = MagicMock()
    engine.begin.return_value = begin

    assert worker.requeue_running_ticket(engine, "t1", reason="sigterm") is False
    assert conn.execute.call_count == 1


def test_reclaim_stale_running_startup_has_no_age_filter():
    conn = MagicMock()
    result = MagicMock()
    result.mappings.return_value.all.return_value = [{"id": "a"}, {"id": "b"}]
    conn.execute.return_value = result
    begin = MagicMock()
    begin.__enter__.return_value = conn
    begin.__exit__.return_value = None
    engine = MagicMock()
    engine.begin.return_value = begin

    ids = worker.reclaim_stale_running(engine, all_running=True)
    assert ids == ["a", "b"]
    select_sql = str(conn.execute.call_args_list[0].args[0])
    assert "make_interval" not in select_sql
    assert "status = 'running'" in select_sql
    # one update returning + one event insert per id
    assert conn.execute.call_count == 1 + 2


def test_reclaim_stale_running_age_filter():
    conn = MagicMock()
    result = MagicMock()
    result.mappings.return_value.all.return_value = []
    conn.execute.return_value = result
    begin = MagicMock()
    begin.__enter__.return_value = conn
    begin.__exit__.return_value = None
    engine = MagicMock()
    engine.begin.return_value = begin

    assert worker.reclaim_stale_running(engine, max_age_minutes=12) == []
    select_sql = str(conn.execute.call_args_list[0].args[0])
    assert "interval '1 minute'" in select_sql
    assert "make_interval" not in select_sql
    params = conn.execute.call_args_list[0].args[1]
    assert params["mins"] == 12.0


def test_verify_before_merge_skips_non_kcw_v2(tmp_path):
    from src.support import git_pr

    git_pr.verify_before_merge(tmp_path, "kcw-api")


def test_verify_before_merge_runs_npm_build(tmp_path, monkeypatch):
    from src.support import git_pr

    main = tmp_path / "main"
    work = tmp_path / "work"
    main.mkdir()
    (main / "node_modules").mkdir()
    work.mkdir()

    calls: list[list[str]] = []

    def fake_run(args, **kwargs):
        calls.append(list(args))
        return MagicMock(returncode=0, stdout="ok", stderr="")

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(git_pr, "repo_root_for", lambda _src: main)
    monkeypatch.setattr(git_pr.subprocess, "run", fake_run)

    git_pr.verify_before_merge(work, "kcw-v2")
    assert (work / "node_modules").is_symlink()
    assert calls and calls[0][:3] == ["npm", "run", "build"]


def test_verify_before_merge_raises_on_build_failure(tmp_path, monkeypatch):
    from src.support import git_pr

    main = tmp_path / "main"
    work = tmp_path / "work"
    main.mkdir()
    (main / "node_modules").mkdir()
    work.mkdir()

    def fake_run(args, **kwargs):
        return MagicMock(returncode=1, stdout="", stderr="Type error: implicit any")

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(git_pr, "repo_root_for", lambda _src: main)
    monkeypatch.setattr(git_pr.subprocess, "run", fake_run)

    try:
        git_pr.verify_before_merge(work, "kcw-v2")
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "npm run build" in str(exc)
        assert "implicit any" in str(exc)


def test_verify_before_merge_requires_supabase_env(tmp_path, monkeypatch):
    from src.support import git_pr

    main = tmp_path / "main"
    work = tmp_path / "work"
    main.mkdir()
    (main / "node_modules").mkdir()
    work.mkdir()

    monkeypatch.delenv("NEXT_PUBLIC_SUPABASE_URL", raising=False)
    monkeypatch.delenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.setattr(git_pr, "repo_root_for", lambda _src: main)

    try:
        git_pr.verify_before_merge(work, "kcw-v2")
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "SUPABASE" in str(exc)


def test_agent_prompt_is_not_a_dangerous_scan():
    """The safety prompt names find and ~/mnt; that must not SIGKILL the agent."""
    from pathlib import Path

    from src.support.git_pr import _is_dangerous_scan
    from src.support.prompt import build_agent_prompt

    wt = Path("/home/hqadmin/projects/.support-worktrees/kcw-v2-8992966940")
    prompt = build_agent_prompt(
        {
            "kind": "improvement",
            "target_label": "ใบสำคัญจ่าย",
            "target_source": "kcw-v2",
            "target_id": "expense",
            "title": "วันที่ใบสำคัญ -> วันที่ชำระ",
            "body": "เปลี่ยน label",
            "target_meta": {"repo": "kcw-v2", "codeRoots": ["src/components/expense/"]},
        },
        attachment_paths=[],
    )
    agent = (
        "/home/hqadmin/.grok/downloads/agent-host-2.0.5-linux-x86_64 -p --force "
        f"--trust --workspace {wt} --output-format text --sandbox enabled {prompt}"
    )
    wrapped = f"bwrap --ro-bind / / -- {agent}"
    assert _is_dangerous_scan(agent, worktree=wt) is False
    assert _is_dangerous_scan(wrapped, worktree=wt) is False
    assert _is_dangerous_scan("find /home/hqadmin -name x", worktree=wt) is True
    assert _is_dangerous_scan(f"find {wt} -name x", worktree=wt) is False
    assert (
        _is_dangerous_scan("find /home/hqadmin/mnt/gdrive -name x", worktree=wt)
        is True
    )
    assert (
        _is_dangerous_scan(
            "bwrap --ro-bind / / -- find /home/hqadmin -name x", worktree=wt
        )
        is True
    )


def test_force_push_branch_treats_matching_remote_tip_as_success(tmp_path, monkeypatch):
    """Agent may push first; force-with-lease then fails with stale info."""
    from src.support import git_pr

    head = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    calls: list[list[str]] = []

    def fake_run(args, *, cwd, check=True, env=None):
        calls.append(list(args))
        cmd = list(args)
        if cmd[:2] == ["git", "fetch"]:
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[:3] == ["git", "push", "-u"]:
            return MagicMock(
                returncode=1,
                stdout="",
                stderr="! [rejected] HEAD -> support/x (stale info)",
            )
        if cmd[:3] == ["git", "rev-parse", "HEAD"]:
            return MagicMock(returncode=0, stdout=f"{head}\n", stderr="")
        if cmd[:3] == ["git", "ls-remote", "--heads"]:
            return MagicMock(
                returncode=0,
                stdout=f"{head}\trefs/heads/support/x\n",
                stderr="",
            )
        raise AssertionError(f"unexpected call: {cmd}")

    monkeypatch.setattr(git_pr, "_run", fake_run)
    git_pr._force_push_branch(tmp_path, "support/x")
    assert any(c[:3] == ["git", "push", "-u"] for c in calls)
    assert sum(1 for c in calls if c[:3] == ["git", "push", "-u"]) == 1


def test_force_push_branch_retries_after_refresh(tmp_path, monkeypatch):
    from src.support import git_pr

    head = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    remote = "cccccccccccccccccccccccccccccccccccccccc"
    pushes = {"n": 0}

    def fake_run(args, *, cwd, check=True, env=None):
        cmd = list(args)
        if cmd[:2] == ["git", "fetch"]:
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[:3] == ["git", "push", "-u"]:
            pushes["n"] += 1
            if pushes["n"] == 1:
                return MagicMock(
                    returncode=1,
                    stdout="",
                    stderr="! [rejected] HEAD -> support/x (stale info)",
                )
            return MagicMock(returncode=0, stdout="ok\n", stderr="")
        if cmd[:3] == ["git", "rev-parse", "HEAD"]:
            return MagicMock(returncode=0, stdout=f"{head}\n", stderr="")
        if cmd[:3] == ["git", "ls-remote", "--heads"]:
            return MagicMock(
                returncode=0,
                stdout=f"{remote}\trefs/heads/support/x\n",
                stderr="",
            )
        raise AssertionError(f"unexpected call: {cmd}")

    monkeypatch.setattr(git_pr, "_run", fake_run)
    git_pr._force_push_branch(tmp_path, "support/x")
    assert pushes["n"] == 2
