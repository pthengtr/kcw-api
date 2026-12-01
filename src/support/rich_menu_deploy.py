"""Detect LINE rich-menu support tickets and deploy the default menu to bot v2."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import requests
from dotenv import load_dotenv

from src.support.git_pr import _run, base_branch

API = "https://api.line.me/v2/bot"
API_DATA = "https://api-data.line.me/v2/bot"

RICH_MENU_DIR = Path("scripts") / "line_rich_menu"
DEFAULT_SPEC = RICH_MENU_DIR / "menu_spec.json"
DEFAULT_IMAGE = RICH_MENU_DIR / "rich_menu.png"

_RICH_MENU_RE = re.compile(
    r"rich[\s_-]*menu|richmenu|ริช\s*เมนู|เมนูด้านล่าง|rich\s*เมนู",
    re.IGNORECASE,
)


def is_rich_menu_request(ticket: dict) -> bool:
    blob = f"{ticket.get('title') or ''}\n{ticket.get('body') or ''}"
    return bool(_RICH_MENU_RE.search(blob))


def worktree_touches_rich_menu(cwd: Path) -> bool:
    """True when the support branch changed files under scripts/line_rich_menu/."""
    base = base_branch()
    diff = _run(
        ["git", "diff", "--name-only", f"origin/{base}...HEAD"],
        cwd=cwd,
        check=False,
    )
    names = (diff.stdout or "").splitlines()
    prefix = str(RICH_MENU_DIR).replace("\\", "/") + "/"
    return any(n.replace("\\", "/").startswith(prefix) for n in names if n.strip())


def should_deploy_rich_menu(ticket: dict, cwd: Path) -> bool:
    if (ticket.get("target_source") or "") != "kcw-api":
        return False
    return is_rich_menu_request(ticket) or worktree_touches_rich_menu(cwd)


def resolve_bot_v2_token() -> str:
    """Prefer explicit override, else LINE_CHANNEL_ACCESS_TOKEN_2 (bot v2)."""
    load_dotenv()
    explicit = (os.getenv("SUPPORT_RICH_MENU_ACCESS_TOKEN") or "").strip()
    if explicit and explicit.lower() not in {"placeholder", "changeme"}:
        return explicit
    token = (os.getenv("LINE_CHANNEL_ACCESS_TOKEN_2") or "").strip()
    if not token or token.lower() in {"placeholder", "changeme"}:
        raise RuntimeError(
            "LINE_CHANNEL_ACCESS_TOKEN_2 missing — cannot deploy rich menu to bot v2"
        )
    return token


def _headers(token: str, *, json_body: bool = False) -> dict[str, str]:
    h = {"Authorization": f"Bearer {token}"}
    if json_body:
        h["Content-Type"] = "application/json"
    return h


def list_rich_menus(token: str) -> list[dict]:
    r = requests.get(f"{API}/richmenu/list", headers=_headers(token), timeout=30)
    r.raise_for_status()
    return list(r.json().get("richmenus") or [])


def get_default_rich_menu_id(token: str) -> str | None:
    r = requests.get(f"{API}/user/all/richmenu", headers=_headers(token), timeout=30)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return (r.json() or {}).get("richMenuId")


def create_rich_menu(token: str, spec: dict) -> str:
    r = requests.post(
        f"{API}/richmenu",
        headers=_headers(token, json_body=True),
        data=json.dumps(spec, ensure_ascii=False).encode("utf-8"),
        timeout=30,
    )
    if not r.ok:
        raise RuntimeError(f"Create rich menu failed ({r.status_code}): {r.text}")
    rich_menu_id = r.json().get("richMenuId")
    if not rich_menu_id:
        raise RuntimeError(f"Unexpected create response: {r.text}")
    return str(rich_menu_id)


def upload_image(token: str, rich_menu_id: str, image_path: Path) -> None:
    content_type = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
    with image_path.open("rb") as f:
        r = requests.post(
            f"{API_DATA}/richmenu/{rich_menu_id}/content",
            headers={**_headers(token), "Content-Type": content_type},
            data=f,
            timeout=60,
        )
    if not r.ok:
        raise RuntimeError(f"Upload image failed ({r.status_code}): {r.text}")


def set_default(token: str, rich_menu_id: str) -> None:
    r = requests.post(
        f"{API}/user/all/richmenu/{rich_menu_id}",
        headers=_headers(token),
        timeout=30,
    )
    if not r.ok:
        raise RuntimeError(f"Set default failed ({r.status_code}): {r.text}")


def delete_rich_menu(token: str, rich_menu_id: str) -> None:
    r = requests.delete(
        f"{API}/richmenu/{rich_menu_id}", headers=_headers(token), timeout=30
    )
    if r.status_code not in (200, 404):
        raise RuntimeError(
            f"Delete rich menu failed ({r.status_code}): {r.text}"
        )


def deploy_default_rich_menu(
    *,
    token: str,
    repo_root: Path,
    keep_old: bool = False,
    spec_path: Path | None = None,
    image_path: Path | None = None,
) -> str:
    """Create/upload/set default rich menu. Returns new richMenuId."""
    spec_file = spec_path or (repo_root / DEFAULT_SPEC)
    image_file = image_path or (repo_root / DEFAULT_IMAGE)
    if not spec_file.is_file():
        raise RuntimeError(f"Missing rich menu spec: {spec_file}")
    if not image_file.is_file():
        raise RuntimeError(
            f"Missing rich menu image: {image_file} (run generate_image.py first)"
        )
    size_kb = image_file.stat().st_size / 1024
    if size_kb > 1024:
        raise RuntimeError(f"Image too large: {size_kb:.0f} KB (LINE max 1 MB)")

    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    existing = list_rich_menus(token)

    rich_menu_id = create_rich_menu(token, spec)
    upload_image(token, rich_menu_id, image_file)
    set_default(token, rich_menu_id)

    if not keep_old:
        for menu in existing:
            mid = menu.get("richMenuId")
            if mid and mid != rich_menu_id:
                delete_rich_menu(token, mid)

    return rich_menu_id


def deploy_rich_menu_for_ticket(cwd: Path, ticket: dict) -> dict:
    """Deploy bot-v2 default rich menu from the support worktree after merge."""
    token = resolve_bot_v2_token()
    rich_menu_id = deploy_default_rich_menu(token=token, repo_root=cwd, keep_old=False)
    return {
        "rich_menu_id": rich_menu_id,
        "channel": "bot_v2",
        "spec": str(DEFAULT_SPEC),
        "ticket_id": str(ticket.get("id") or ""),
    }
