from __future__ import annotations

import os
import re
import signal
import shutil
import subprocess
import threading
import time
from pathlib import Path


def base_branch() -> str:
    """Both kcw-api and kcw-v2 use `master` (not `main`)."""
    return (os.getenv("SUPPORT_BASE_BRANCH") or "master").strip() or "master"


def _run(
    args: list[str],
    *,
    cwd: Path,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    proc = subprocess.run(
        args,
        cwd=str(cwd),
        check=False,
        text=True,
        capture_output=True,
        env=merged,
    )
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(
            f"Command {args!r} failed ({proc.returncode})"
            + (f": {detail}" if detail else "")
        )
    return proc


def repo_root_for(target_source: str) -> Path:
    if target_source == "kcw-api":
        return Path(
            os.getenv("SUPPORT_REPO_KCW_API", "/home/hqadmin/projects/kcw-api")
        )
    if target_source == "kcw-v2":
        return Path(
            os.getenv("SUPPORT_REPO_KCW_V2", "/home/hqadmin/projects/kcw-v2")
        )
    raise ValueError(f"Unknown target_source: {target_source}")


def worktrees_root() -> Path:
    root = Path(
        os.getenv(
            "SUPPORT_WORKTREES_DIR",
            "/home/hqadmin/projects/.support-worktrees",
        )
    )
    root.mkdir(parents=True, exist_ok=True)
    return root


def prepare_worktree(ticket_id: str, target_source: str) -> tuple[Path, str]:
    """Fetch base branch and create a dedicated worktree. Returns (cwd, branch)."""
    main_repo = repo_root_for(target_source)
    base = base_branch()
    short = ticket_id.replace("-", "")[:10]
    branch = f"support/{short}"
    worktree = worktrees_root() / f"{target_source}-{short}"

    if worktree.exists():
        shutil.rmtree(worktree)

    _run(["git", "fetch", "origin", base], cwd=main_repo)
    # Drop stale remote branch tip if we re-run the same short id.
    _run(
        ["git", "push", "origin", "--delete", branch],
        cwd=main_repo,
        check=False,
    )
    _run(
        ["git", "worktree", "prune"],
        cwd=main_repo,
        check=False,
    )
    _run(
        [
            "git",
            "worktree",
            "add",
            "-B",
            branch,
            str(worktree),
            f"origin/{base}",
        ],
        cwd=main_repo,
    )
    # Before the sandboxed agent runs (it drops toolchain under .tools/).
    _ensure_worktree_excludes(worktree)
    return worktree, branch


def remove_worktree(ticket_id: str, target_source: str) -> None:
    main_repo = repo_root_for(target_source)
    short = ticket_id.replace("-", "")[:10]
    worktree = worktrees_root() / f"{target_source}-{short}"
    if worktree.exists():
        _run(
            ["git", "worktree", "remove", "--force", str(worktree)],
            cwd=main_repo,
            check=False,
        )
        if worktree.exists():
            shutil.rmtree(worktree, ignore_errors=True)


# Sandbox / local junk the agent must never push (esp. Cursor --sandbox .tools/).
_NEVER_COMMIT_PATHSPECS = (
    ".tools",
    ".tools/**",
    ".venv",
    ".venv/**",
    "node_modules",
    "node_modules/**",
)
# GitHub hard limit is 100 MiB; fail early with margin.
_MAX_PUSH_FILE_BYTES = 95 * 1024 * 1024


def has_changes(cwd: Path) -> bool:
    """True if the worktree has any tracked/untracked changes git can see."""
    staged = _run(["git", "status", "--porcelain"], cwd=cwd)
    return bool(staged.stdout.strip())


def _has_staged_changes(cwd: Path) -> bool:
    proc = _run(["git", "diff", "--cached", "--quiet"], cwd=cwd, check=False)
    # exit 1 => differences exist; 0 => clean index vs HEAD
    return proc.returncode == 1


def _git_dir(cwd: Path) -> Path:
    out = _run(["git", "rev-parse", "--git-dir"], cwd=cwd)
    p = Path(out.stdout.strip())
    return p if p.is_absolute() else (cwd / p).resolve()


def _ensure_worktree_excludes(cwd: Path) -> None:
    """Append never-commit paths to this worktree's info/exclude (local only)."""
    exclude = _git_dir(cwd) / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    lines = existing.splitlines()
    to_add = [
        p
        for p in (".tools/", ".venv/", "node_modules/")
        if p not in lines and f"/{p}" not in lines
    ]
    if not to_add:
        return
    with exclude.open("a", encoding="utf-8") as fh:
        if existing and not existing.endswith("\n"):
            fh.write("\n")
        fh.write("# support-worker: never commit sandbox / local toolchains\n")
        for p in to_add:
            fh.write(f"{p}\n")


def _unstage_never_commit(cwd: Path) -> None:
    _run(
        ["git", "reset", "-q", "--", *_NEVER_COMMIT_PATHSPECS],
        cwd=cwd,
        check=False,
    )


def _staged_oversized_files(cwd: Path) -> list[tuple[str, int]]:
    """Return (path, size) for staged files over the push limit."""
    listed = _run(
        ["git", "diff", "--cached", "--name-only", "-z"],
        cwd=cwd,
        check=False,
    )
    names = [n for n in (listed.stdout or "").split("\0") if n]
    oversized: list[tuple[str, int]] = []
    for name in names:
        # Prefer blob size from index (handles deletes / renames safely).
        size_proc = _run(
            ["git", "cat-file", "-s", f":{name}"],
            cwd=cwd,
            check=False,
        )
        if size_proc.returncode != 0:
            continue
        try:
            size = int((size_proc.stdout or "").strip())
        except ValueError:
            continue
        if size > _MAX_PUSH_FILE_BYTES:
            oversized.append((name, size))
    return oversized


def commit_all(cwd: Path, message: str) -> None:
    """Stage and commit ticket changes, never sandbox toolchains or huge blobs."""
    _ensure_worktree_excludes(cwd)
    _run(["git", "add", "-A"], cwd=cwd)
    _unstage_never_commit(cwd)

    oversized = _staged_oversized_files(cwd)
    if oversized:
        detail = ", ".join(
            f"{path} ({size / (1024 * 1024):.1f} MB)" for path, size in oversized
        )
        for path, _size in oversized:
            _run(["git", "reset", "-q", "--", path], cwd=cwd, check=False)
        raise RuntimeError(
            "Refusing to commit file(s) over GitHub's size limit "
            f"(>{_MAX_PUSH_FILE_BYTES // (1024 * 1024)} MB): {detail}. "
            "Unstaged them; fix the agent output and retry."
        )

    if not _has_staged_changes(cwd):
        return
    _run(["git", "commit", "-m", message], cwd=cwd)


def _node_path_env() -> dict[str, str]:
    """Prefer ~/.local/node/bin (HQ install) so npm/next resolve outside agent sandbox."""
    node_bin = Path.home() / ".local" / "node" / "bin"
    path = os.environ.get("PATH", "")
    if node_bin.is_dir():
        prefix = str(node_bin)
        parts = path.split(":") if path else []
        if prefix not in parts:
            path = f"{prefix}:{path}" if path else prefix
    return {"PATH": path}


def _ensure_worktree_node_modules(worktree: Path, main_repo: Path) -> None:
    """Support worktrees do not copy node_modules; symlink the main clone's install."""
    dest = worktree / "node_modules"
    if dest.exists() or dest.is_symlink():
        return
    src = main_repo / "node_modules"
    if not src.is_dir():
        raise RuntimeError(
            f"Missing node_modules at {src}; cannot verify kcw-v2 build. "
            "Run npm ci in the main kcw-v2 clone."
        )
    dest.symlink_to(src, target_is_directory=True)


def _kcw_v2_build_env() -> dict[str, str]:
    """Env for ``npm run build``: Node on PATH + Supabase vars Next prerender needs.

    Support worker already loads ``kcw-api/.env`` (SUPABASE_URL / SUPABASE_KEY /
    SUPABASE_SERVICE_ROLE_KEY). Map those onto the NEXT_PUBLIC_* names Vercel uses.
    """
    env = os.environ.copy()
    env.update(_node_path_env())
    env.setdefault("NEXT_TELEMETRY_DISABLED", "1")
    env.setdefault("CI", "1")

    url = (
        env.get("NEXT_PUBLIC_SUPABASE_URL")
        or env.get("SUPABASE_URL")
        or ""
    ).strip()
    anon = (
        env.get("NEXT_PUBLIC_SUPABASE_ANON_KEY")
        or env.get("SUPABASE_ANON_KEY")
        or env.get("SUPABASE_KEY")
        or ""
    ).strip()
    service = (
        env.get("SUPABASE_SERVICE_KEY")
        or env.get("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    ).strip()
    if url:
        env["NEXT_PUBLIC_SUPABASE_URL"] = url
        env.setdefault("SUPABASE_URL", url)
    if anon:
        env["NEXT_PUBLIC_SUPABASE_ANON_KEY"] = anon
    if service:
        env["SUPABASE_SERVICE_KEY"] = service
        env.setdefault("SUPABASE_SERVICE_ROLE_KEY", service)
    return env


def verify_before_merge(cwd: Path, target_source: str) -> None:
    """Block support merges that would fail production deploy.

    kcw-v2: run ``npm run build`` (same lint + typecheck gate as Vercel).
    """
    if target_source != "kcw-v2":
        return

    main_repo = repo_root_for("kcw-v2")
    _ensure_worktree_node_modules(cwd, main_repo)

    timeout_sec = int((os.getenv("SUPPORT_BUILD_TIMEOUT_SEC") or "600").strip() or "600")
    env = _kcw_v2_build_env()
    if not env.get("NEXT_PUBLIC_SUPABASE_URL") or not env.get(
        "NEXT_PUBLIC_SUPABASE_ANON_KEY"
    ):
        raise RuntimeError(
            "kcw-v2 build gate needs NEXT_PUBLIC_SUPABASE_URL and "
            "NEXT_PUBLIC_SUPABASE_ANON_KEY (or SUPABASE_URL + SUPABASE_KEY in "
            "kcw-api/.env)."
        )

    print(f"[support] verifying kcw-v2 build in {cwd}")
    proc = subprocess.run(
        ["npm", "run", "build"],
        cwd=str(cwd),
        check=False,
        text=True,
        capture_output=True,
        env=env,
        timeout=timeout_sec,
    )
    if proc.returncode == 0:
        print("[support] kcw-v2 build ok")
        return

    detail = (proc.stderr or proc.stdout or "").strip()
    if len(detail) > 6000:
        detail = detail[-6000:]
    raise RuntimeError(
        "kcw-v2 `npm run build` failed — refusing to push/merge "
        "(matches Vercel production gate).\n"
        + detail
    )


def _pr_state(cwd: Path, pr_url: str) -> tuple[str | None, str | None]:
    """Return (state, merge_sha) for a PR URL."""
    view = _run(
        [
            "gh",
            "pr",
            "view",
            pr_url,
            "--json",
            "state,mergeCommit",
            "--jq",
            "[.state, (.mergeCommit.oid // \"\")] | @tsv",
        ],
        cwd=cwd,
        check=False,
    )
    if view.returncode != 0 or not view.stdout.strip():
        return None, None
    parts = view.stdout.strip().split("\t")
    state = parts[0] if parts else None
    sha = parts[1] if len(parts) > 1 and parts[1] else None
    return state, sha


def _merge_output_means_already_merged(text: str) -> bool:
    low = (text or "").lower()
    return "already merged" in low or "pull request is not mergeable: closed" in low


def _remote_branch_sha(cwd: Path, branch: str) -> str | None:
    """Current tip of origin/branch via ls-remote, or None if missing."""
    remote = _run(
        ["git", "ls-remote", "--heads", "origin", branch],
        cwd=cwd,
        check=False,
    )
    if remote.returncode != 0:
        return None
    line = (remote.stdout or "").strip().splitlines()
    if not line:
        return None
    sha = line[0].split()[0].strip()
    return sha or None


def _refresh_remote_tracking_branch(cwd: Path, branch: str) -> None:
    """Point refs/remotes/origin/<branch> at the live remote tip for lease checks."""
    _run(
        [
            "git",
            "fetch",
            "origin",
            f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
        ],
        cwd=cwd,
        check=False,
    )


def _force_push_branch(cwd: Path, branch: str) -> None:
    """Push HEAD to origin/branch with --force-with-lease.

    Reopens often hit ``stale info`` when the agent already pushed the same tip
    (or the remote tracking ref was never fetched). Treat an identical remote
    tip as success; otherwise refresh the lease expectation and retry once.
    """
    _refresh_remote_tracking_branch(cwd, branch)
    push = _run(
        ["git", "push", "-u", "origin", f"HEAD:{branch}", "--force-with-lease"],
        cwd=cwd,
        check=False,
    )
    if push.returncode == 0:
        return

    head = _run(["git", "rev-parse", "HEAD"], cwd=cwd).stdout.strip()
    remote_sha = _remote_branch_sha(cwd, branch)
    if remote_sha and remote_sha == head:
        return

    _refresh_remote_tracking_branch(cwd, branch)
    _run(
        ["git", "push", "-u", "origin", f"HEAD:{branch}", "--force-with-lease"],
        cwd=cwd,
    )


def push_and_pr_merge(
    cwd: Path,
    *,
    branch: str,
    title: str,
    body: str,
) -> tuple[str, str | None]:
    """Push branch, create PR, squash-merge. Returns (pr_url, merge_sha).

    Do not pass ``--delete-branch`` to ``gh pr merge`` from a support worktree:
    after merge, gh tries to check out the base branch locally, which fails when
    ``master`` is already checked out in the primary clone.
    """
    _force_push_branch(cwd, branch)

    create = _run(
        [
            "gh",
            "pr",
            "create",
            "--base",
            base_branch(),
            "--head",
            branch,
            "--title",
            title[:200],
            "--body",
            body,
        ],
        cwd=cwd,
        check=False,
    )
    if create.returncode != 0:
        # Maybe PR already exists for this branch (or agent already opened one).
        view = _run(
            ["gh", "pr", "view", branch, "--json", "url", "--jq", ".url"],
            cwd=cwd,
            check=False,
        )
        if view.returncode != 0 or not view.stdout.strip():
            raise RuntimeError(
                f"gh pr create failed: {create.stderr or create.stdout}"
            )
        pr_url = view.stdout.strip()
    else:
        pr_url = create.stdout.strip().splitlines()[-1].strip()

    state, merge_sha = _pr_state(cwd, pr_url)
    if state == "MERGED":
        # Agent may have already merged; treat as success.
        _run(["git", "push", "origin", "--delete", branch], cwd=cwd, check=False)
        return pr_url, merge_sha

    merge = _run(
        [
            "gh",
            "pr",
            "merge",
            pr_url,
            "--squash",
            "--admin",
        ],
        cwd=cwd,
        check=False,
    )
    if merge.returncode != 0:
        # Retry without --admin in case admin flag is unavailable.
        merge = _run(
            [
                "gh",
                "pr",
                "merge",
                pr_url,
                "--squash",
            ],
            cwd=cwd,
            check=False,
        )

    out = (merge.stderr or merge.stdout or "").strip()
    state, merge_sha = _pr_state(cwd, pr_url)
    if merge.returncode != 0 and state != "MERGED" and not _merge_output_means_already_merged(out):
        raise RuntimeError(f"gh pr merge failed: {out}")

    if state != "MERGED":
        # Race: merge reported already-merged; re-check once.
        state, merge_sha = _pr_state(cwd, pr_url)
    if state != "MERGED":
        raise RuntimeError(f"gh pr merge failed: {out or 'PR not merged'}")

    # Remote-only cleanup; never ask gh to switch this worktree onto master.
    _run(["git", "push", "origin", "--delete", branch], cwd=cwd, check=False)
    return pr_url, merge_sha


def data_query_cwd() -> Path:
    """Working directory for answer-only data_query tickets (no git worktree)."""
    raw = (
        os.getenv("SUPPORT_DATA_QUERY_CWD")
        or "/home/hqadmin/projects/kcw-analytic"
    ).strip()
    path = Path(raw)
    if not path.is_dir():
        raise RuntimeError(f"SUPPORT_DATA_QUERY_CWD is not a directory: {path}")
    return path


# Broad home / FUSE scans hang on rclone mounts under ~/mnt. Kill early.
_BROAD_FIND_RE = re.compile(
    r"(?:^|\s)(?:find|fd|fdfind)\s+(?:-[^\s]+\s+)*"
    r"(?:/home/hqadmin(?:/mnt)?(?:\s|$)|/\s|/home(?:\s|$))",
)
_MNT_SCAN_RE = re.compile(r"/home/hqadmin/mnt(?:/|\s|$)")


def _read_cmdline(pid: int) -> str:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()


def _read_stat_start_ticks(pid: int) -> int | None:
    try:
        # /proc/<pid>/stat field 22 is starttime (clock ticks after boot).
        fields = Path(f"/proc/{pid}/stat").read_text().split()
        return int(fields[21])
    except (OSError, IndexError, ValueError):
        return None


def _process_age_sec(pid: int, *, ticks_per_sec: float, boot_time: float) -> float:
    start = _read_stat_start_ticks(pid)
    if start is None:
        return 0.0
    return max(0.0, time.time() - (boot_time + start / ticks_per_sec))


def _boot_time_sec() -> float:
    try:
        for line in Path("/proc/stat").read_text().splitlines():
            if line.startswith("btime "):
                return float(line.split()[1])
    except OSError:
        pass
    return time.time()


def _iter_descendant_pids(root_pid: int) -> set[int]:
    """Best-effort walk of /proc for children of root_pid (incl. root)."""
    children: dict[int, list[int]] = {}
    try:
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            try:
                status = (entry / "status").read_text()
            except OSError:
                continue
            ppid = None
            for line in status.splitlines():
                if line.startswith("PPid:"):
                    ppid = int(line.split()[1])
                    break
            if ppid is None:
                continue
            children.setdefault(ppid, []).append(pid)
    except OSError:
        return {root_pid}

    found = {root_pid}
    stack = [root_pid]
    while stack:
        cur = stack.pop()
        for child in children.get(cur, []):
            if child not in found:
                found.add(child)
                stack.append(child)
    return found


def _is_agent_binary(token: str) -> bool:
    name = Path(token).name
    return name in {"agent", "grok"} or name.startswith("agent-host")


def _is_agent_invocation(cmdline: str) -> bool:
    """True for the support agent process, including its bubblewrap wrapper.

    The prompt is a single argv and names ``find`` and ``/home/hqadmin/mnt``
    as paths the model must not scan. That text is not itself a crawl.
    """
    tokens = cmdline.split()
    if not tokens:
        return False
    if _is_agent_binary(tokens[0]):
        return True
    if Path(tokens[0]).name in {"bwrap", "bubblewrap"}:
        return any(_is_agent_binary(tok) for tok in tokens[1:])
    return False


def _is_dangerous_scan(cmdline: str, *, worktree: Path) -> bool:
    """True for home-wide / mount-wide filesystem crawls that wedge on FUSE."""
    if not cmdline:
        return False
    if _is_agent_invocation(cmdline):
        return False
    wt = str(worktree)
    # Explicit worktree-scoped find is OK.
    if wt in cmdline and not _MNT_SCAN_RE.search(cmdline):
        return False
    if _BROAD_FIND_RE.search(cmdline):
        return True
    if _MNT_SCAN_RE.search(cmdline) and re.search(
        r"(?:^|\s)(?:find|fd|fdfind|rg|grep|locate)\s", cmdline
    ):
        return True
    return False


def _kill_process_group(pid: int, *, sig: int = signal.SIGKILL) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        try:
            os.kill(pid, sig)
        except OSError:
            pass


def _watch_and_reap_dangerous_scans(
    root_pid: int,
    *,
    worktree: Path,
    stop: threading.Event,
    grace_sec: float,
) -> list[str]:
    """Kill descendant scans that crawl $HOME or ~/mnt (rclone FUSE hang risk)."""
    killed: list[str] = []
    ticks = float(os.sysconf("SC_CLK_TCK"))
    boot = _boot_time_sec()
    while not stop.wait(2.0):
        for pid in _iter_descendant_pids(root_pid):
            if pid == root_pid:
                continue
            cmd = _read_cmdline(pid)
            if not _is_dangerous_scan(cmd, worktree=worktree):
                continue
            age = _process_age_sec(pid, ticks_per_sec=ticks, boot_time=boot)
            if age < grace_sec:
                continue
            try:
                os.kill(pid, signal.SIGKILL)
                killed.append(f"pid={pid} age={age:.0f}s cmd={cmd[:240]}")
                print(
                    f"[support] killed dangerous scan: pid={pid} "
                    f"age={age:.0f}s cmd={cmd[:200]}"
                )
            except OSError:
                pass
    return killed


def run_local_agent(
    *,
    cwd: Path,
    prompt: str,
    timeout_sec: int | None = None,
    sandbox: bool = True,
) -> str:
    """Run Cursor CLI agent in ``cwd``.

    Hardening vs FUSE hangs under ``~/mnt``:
    - optional ``--sandbox enabled`` (code tickets) to keep tools in-workspace
    - own process group so timeouts can SIGKILL the whole tree
    - watchdog kills home-wide / mount-wide ``find`` scans quickly
    """
    agent_bin = os.getenv("SUPPORT_AGENT_BIN") or os.getenv("CURSOR_AGENT") or "agent"
    api_key = os.getenv("CURSOR_API_KEY") or ""
    if timeout_sec is None:
        timeout_sec = int(os.getenv("SUPPORT_AGENT_TIMEOUT_SEC", str(45 * 60)))
    grace_sec = float(os.getenv("SUPPORT_SCAN_KILL_GRACE_SEC", "12"))
    sandbox_env = (os.getenv("SUPPORT_AGENT_SANDBOX") or "").strip().lower()
    if sandbox_env in ("0", "false", "off", "disabled"):
        sandbox = False
    elif sandbox_env in ("1", "true", "on", "enabled"):
        sandbox = True

    cmd = [
        agent_bin,
        "-p",
        "--force",
        "--trust",
        "--workspace",
        str(cwd),
        "--output-format",
        "text",
    ]
    if sandbox:
        cmd.extend(["--sandbox", "enabled"])
    cmd.append(prompt)

    env = {**os.environ}
    if api_key:
        env["CURSOR_API_KEY"] = api_key

    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        start_new_session=True,
    )
    assert proc.pid is not None

    stop = threading.Event()
    killed_scans: list[str] = []

    def _watch() -> None:
        killed_scans.extend(
            _watch_and_reap_dangerous_scans(
                proc.pid,
                worktree=cwd.resolve(),
                stop=stop,
                grace_sec=grace_sec,
            )
        )

    watcher = threading.Thread(target=_watch, name="support-scan-watch", daemon=True)
    watcher.start()

    try:
        stdout, stderr = proc.communicate(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc.pid)
        try:
            stdout, stderr = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            _kill_process_group(proc.pid)
            stdout, stderr = proc.communicate()
        raise RuntimeError(
            f"agent timed out after {timeout_sec}s: "
            f"{(stderr or stdout or '')[-4000:]}"
        ) from None
    finally:
        stop.set()
        watcher.join(timeout=5)
        if proc.poll() is None:
            _kill_process_group(proc.pid)

    if proc.returncode != 0:
        detail = (stderr or stdout or "")[-4000:]
        if killed_scans:
            detail = (
                f"{detail}\n[support] also killed dangerous scans: "
                + "; ".join(killed_scans[-5:])
            )
        raise RuntimeError(f"agent failed ({proc.returncode}): {detail}")
    return (stdout or "")[-8000:]
