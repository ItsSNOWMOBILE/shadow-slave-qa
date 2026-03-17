"""
upload_emojis.py
----------------
Uploads every PNG in assets/sprites/ as a Discord application emoji,
then saves the name -> emoji_id mapping to assets/emoji_ids.json.

Already-uploaded emojis (by name) are skipped, so re-running is safe.

Usage:
    python scripts/upload_emojis.py          # upload everything
    python scripts/upload_emojis.py --dry-run
    python scripts/upload_emojis.py --delete-all  # wipe all app emojis first
"""

import argparse
import base64
import json
import sys
import time
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

ROOT       = Path(__file__).resolve().parent.parent
CONFIG     = ROOT / "config.json"
SPRITES    = ROOT / "assets" / "sprites"
EMOJI_MAP  = ROOT / "assets" / "emoji_ids.json"

APP_ID     = "1174011028363817052"
API_BASE   = "https://discord.com/api/v10"

# Delay between successful creates to stay well inside Discord rate limits
POST_DELAY = 1.5   # seconds


def load_token() -> str:
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)["token"]


def headers(token: str) -> dict:
    return {"Authorization": f"Bot {token}"}


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def list_existing(token: str) -> dict:
    """Return {name: id} for every emoji already uploaded to this app."""
    url = f"{API_BASE}/applications/{APP_ID}/emojis"
    r = requests.get(url, headers=headers(token), timeout=30)
    r.raise_for_status()
    items = r.json().get("items", [])
    return {e["name"]: e["id"] for e in items}


def create_emoji(token: str, name: str, png_path: Path) -> str:
    """Upload one emoji, return its Discord snowflake ID."""
    image_b64 = base64.b64encode(png_path.read_bytes()).decode()
    payload = {
        "name":  name,
        "image": f"data:image/png;base64,{image_b64}",
    }
    url = f"{API_BASE}/applications/{APP_ID}/emojis"
    r = requests.post(url, headers=headers(token), json=payload, timeout=30)
    r.raise_for_status()
    return r.json()["id"]


def delete_emoji(token: str, emoji_id: str) -> None:
    url = f"{API_BASE}/applications/{APP_ID}/emojis/{emoji_id}"
    r = requests.delete(url, headers=headers(token), timeout=30)
    if r.status_code != 204:
        r.raise_for_status()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run",    action="store_true",
                        help="List what would be uploaded without calling the API")
    parser.add_argument("--delete-all", action="store_true",
                        help="Delete every app emoji before uploading (clean slate)")
    args = parser.parse_args()

    token = load_token()

    # Collect all sprites
    pngs = sorted(SPRITES.rglob("*.png"))
    if not pngs:
        print("ERROR: no PNGs found in assets/sprites/")
        sys.exit(1)

    if args.dry_run:
        print(f"Dry run -- {len(pngs)} sprites found:")
        for p in pngs:
            print(f"  {p.stem:<40}  {p}")
        return

    # Fetch already-uploaded emojis
    print(f"\nFetching existing app emojis for application {APP_ID}...")
    existing = list_existing(token)
    print(f"  Already uploaded: {len(existing)}")

    # Optional wipe
    if args.delete_all and existing:
        print(f"\n  --delete-all: removing {len(existing)} existing emojis...")
        for name, eid in existing.items():
            delete_emoji(token, eid)
            print(f"  deleted  {name}")
            time.sleep(0.5)
        existing = {}
        print()

    # Load current saved map (may have IDs from previous runs)
    if EMOJI_MAP.exists():
        with open(EMOJI_MAP, encoding="utf-8") as f:
            saved_map: dict = json.load(f)
    else:
        saved_map = {}

    # Merge existing Discord state into saved map
    saved_map.update(existing)

    total  = len(pngs)
    done   = 0
    skip   = 0
    ok     = 0
    failed = 0

    print(f"\nUploading {total} sprites...")
    print("=" * 55)

    for png in pngs:
        name = png.stem
        done += 1

        if name in existing:
            skip += 1
            print(f"  [SKIP] {done:>3}/{total}  {name}")
            continue

        try:
            emoji_id = create_emoji(token, name, png)
            saved_map[name] = emoji_id
            ok += 1
            print(f"  [OK]   {done:>3}/{total}  {name:<40}  id={emoji_id}")
            time.sleep(POST_DELAY)

        except requests.HTTPError as exc:
            failed += 1
            print(f"  [FAIL] {done:>3}/{total}  {name}  --  {exc.response.status_code} {exc.response.text[:120]}")
            if exc.response.status_code == 429:
                # Honor Discord's retry_after if present
                retry = exc.response.json().get("retry_after", 5)
                print(f"           rate limited -- sleeping {retry}s")
                time.sleep(float(retry))

        except Exception as exc:
            failed += 1
            print(f"  [FAIL] {done:>3}/{total}  {name}  --  {exc}")

    # Save updated map
    EMOJI_MAP.parent.mkdir(parents=True, exist_ok=True)
    with open(EMOJI_MAP, "w", encoding="utf-8") as f:
        json.dump(saved_map, f, indent=2, sort_keys=True)

    print("=" * 55)
    print(f"  Uploaded : {ok}")
    print(f"  Skipped  : {skip}")
    print(f"  Failed   : {failed}")
    print(f"  Map saved: {EMOJI_MAP.relative_to(ROOT)}")
    print("=" * 55)

    if failed:
        print(f"\n  {failed} failed -- re-run to retry (successful ones are skipped)")
        sys.exit(1)


if __name__ == "__main__":
    main()
