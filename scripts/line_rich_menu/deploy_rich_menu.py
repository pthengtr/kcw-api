#!/usr/bin/env python3
"""
Create / replace the default LINE rich menu for KCW tools.

Requires LINE_CHANNEL_ACCESS_TOKEN in the environment or repo-root .env.
For bot v2, override with LINE_CHANNEL_ACCESS_TOKEN_2:
  LINE_CHANNEL_ACCESS_TOKEN=$LINE_CHANNEL_ACCESS_TOKEN_2 \\
    python scripts/line_rich_menu/deploy_rich_menu.py

Usage:
  source /workspace/.venv/bin/activate   # optional
  python scripts/line_rich_menu/generate_image.py
  python scripts/line_rich_menu/deploy_rich_menu.py
  python scripts/line_rich_menu/deploy_rich_menu.py --dry-run
  python scripts/line_rich_menu/deploy_rich_menu.py --keep-old   # do not delete previous defaults
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
SPEC_PATH = ROOT / "menu_spec.json"
IMAGE_PATH = ROOT / "rich_menu.png"

# Allow `python scripts/line_rich_menu/deploy_rich_menu.py` from repo root.
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from src.support.rich_menu_deploy import (  # noqa: E402
    deploy_default_rich_menu,
    get_default_rich_menu_id,
    list_rich_menus,
)


def _cli_token() -> str:
    load_dotenv(REPO / ".env")
    token = (os.getenv("LINE_CHANNEL_ACCESS_TOKEN") or "").strip()
    if not token or token.lower() in {"placeholder", "changeme"}:
        raise SystemExit(
            "LINE_CHANNEL_ACCESS_TOKEN is missing. Set it in .env or the environment, then re-run."
        )
    return token


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy KCW LINE rich menu")
    parser.add_argument("--dry-run", action="store_true", help="Print plan only; no API writes")
    parser.add_argument(
        "--keep-old",
        action="store_true",
        help="Do not delete previously listed rich menus after switching default",
    )
    parser.add_argument("--image", type=Path, default=IMAGE_PATH)
    parser.add_argument("--spec", type=Path, default=SPEC_PATH)
    args = parser.parse_args()

    if not args.spec.is_file():
        raise SystemExit(f"Missing spec: {args.spec}")
    if not args.image.is_file():
        raise SystemExit(f"Missing image: {args.image} (run generate_image.py first)")

    size_kb = args.image.stat().st_size / 1024
    if size_kb > 1024:
        raise SystemExit(f"Image too large: {size_kb:.0f} KB (LINE max 1 MB)")

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    print("Rich menu plan")
    print(f"  name: {spec.get('name')}")
    print(f"  size: {spec['size']['width']}x{spec['size']['height']}")
    print(f"  chatBarText: {spec.get('chatBarText')}")
    print(f"  image: {args.image} ({size_kb:.1f} KB)")
    for i, area in enumerate(spec.get("areas") or [], 1):
        action = area.get("action") or {}
        print(f"  area {i}: {action.get('label')} → message «{action.get('text')}»")

    if args.dry_run:
        print("Dry run — no changes made.")
        return 0

    token = _cli_token()
    previous_default = get_default_rich_menu_id(token)
    existing = list_rich_menus(token)
    print(f"Existing rich menus: {len(existing)}")
    if previous_default:
        print(f"Current default: {previous_default}")

    try:
        rich_menu_id = deploy_default_rich_menu(
            token=token,
            repo_root=REPO,
            keep_old=args.keep_old,
            spec_path=args.spec,
            image_path=args.image,
        )
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc

    print(f"Created: {rich_menu_id}")
    print("Uploaded image")
    print(f"Set as default for all users: {rich_menu_id}")
    if not args.keep_old:
        for menu in existing:
            mid = menu.get("richMenuId")
            if mid and mid != rich_menu_id:
                print(f"Deleted old menu: {mid} ({menu.get('name')})")
    print("Done. Open the OA chat on LINE to verify the rich menu.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
