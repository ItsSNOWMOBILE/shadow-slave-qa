"""
generate_sprites.py
-------------------
Reads assets/sprite_prompts.txt, generates every sprite via the official
PixelLab Python SDK, and saves PNGs to assets/sprites/<category>/<id>.png

The SDK is synchronous, so we run generations in a thread pool to keep
multiple requests in-flight at once.

Setup:
    pip install pixellab
    # .env at project root must contain:
    PIXELLAB_SECRET=your-key-here

Usage:
    python scripts/generate_sprites.py              # generate everything
    python scripts/generate_sprites.py --limit 3    # style test (3 sprites)
    python scripts/generate_sprites.py --only fish  # one category
    python scripts/generate_sprites.py --dry-run    # parse only, no API calls

Options:
    --dry-run   Parse and print all sprites without calling the API
    --only      Comma-separated output categories:
                  fish, gear, consumables, materials, ui, achievements, titles
    --force     Re-generate sprites that already exist on disk
    --workers   Thread pool size / concurrent requests (default 10)
    --limit     Stop after N sprites
    --bitforge  Use Bitforge engine instead of Pixflux.
                  Bitforge is faster and supports a style reference image for
                  consistent art style across all sprites.
    --style     Path to a PNG to use as the Bitforge style anchor.
                  Defaults to assets/sprites/fish/minnow.png (already generated).
"""

import argparse
import os
import re
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# Kill any API call that hangs for more than 5 minutes — without this the
# script can freeze indefinitely waiting for a response that never arrives.
socket.setdefaulttimeout(300)

import pixellab
from PIL import Image

# One client per thread — avoids connection pool exhaustion when sharing a
# single client across many concurrent threads.
_thread_local = threading.local()

def _get_client() -> pixellab.Client:
    if not hasattr(_thread_local, "client"):
        _thread_local.client = pixellab.Client.from_env_file(str(_ENV_FILE))
    return _thread_local.client

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

ROOT         = Path(__file__).resolve().parent.parent
PROMPTS_FILE = ROOT / "assets" / "sprite_prompts.txt"
OUT_DIR      = ROOT / "assets" / "sprites"
_ENV_FILE    = ROOT / ".env"

# ---------------------------------------------------------------------------
# Prompt constants
# ---------------------------------------------------------------------------

BASE_PREFIX = (
    "pixel art, RPG game icon, 64x64, transparent background, black outline, "
    "retro 16-bit game sprite, clean sharp pixels, no anti-aliasing, no dithering, "
    "no text, no watermark, centered composition, single item on transparent background, "
    "game asset sprite sheet style, vibrant colors, "
)

NEGATIVE_PROMPT = (
    "blurry, photorealistic, 3D render, gradient background, watermark, text, labels, "
    "anti-aliasing, noise, jpeg artifacts, low quality, background scenery, shadows, "
    "multiple items, border frame, realistic shading, smooth gradients, painting style"
)

IMAGE_SIZE = {"width": 64, "height": 64}

# ---------------------------------------------------------------------------
# Section -> output subdirectory mapping
# ---------------------------------------------------------------------------

SECTION_MAP = {
    "FISH":              "fish",
    "RODS":              "gear",
    "REELS":             "gear",
    "FISHING LINES":     "gear",
    "HOOKS":             "gear",
    "TACKLE BOXES":      "gear",
    "VESTS":             "gear",
    "BOATS":             "gear",
    "BAITS":             "consumables",
    "LURES":             "consumables",
    "CRAFTING":          "materials",
    "CONSUMABLE BUFFS":  "consumables",
    "UI":                "ui",
    "RARITY GEM":        "ui",
    "MISC UI":           "ui",
    "ACHIEVEMENT":       "achievements",
    "TITLES":            "titles",
}

# ---------------------------------------------------------------------------
# Prompt file parser
# ---------------------------------------------------------------------------

def parse_prompts(path: Path) -> list:
    sprites = []
    current_category = "misc"

    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()

            if not line or line.startswith("=") or line.startswith("-") or line.startswith("#"):
                continue

            if "|" not in line:
                upper = line.upper()
                for key, subdir in SECTION_MAP.items():
                    if key in upper:
                        current_category = subdir
                        break
                continue

            parts = line.split("|", 1)
            if len(parts) != 2:
                continue

            sprite_id   = parts[0].strip()
            description = parts[1].strip()

            if not sprite_id or " " in sprite_id:
                continue

            out_path = OUT_DIR / current_category / f"{sprite_id}.png"
            sprites.append({
                "id":       sprite_id,
                "prompt":   BASE_PREFIX + description,
                "category": current_category,
                "out_path": out_path,
            })

    return sprites

# ---------------------------------------------------------------------------
# Progress tracker
# ---------------------------------------------------------------------------

class Progress:
    """Thread-safe progress tracker with live terminal output."""

    BAR_WIDTH = 28

    def __init__(self, total: int, workers: int):
        self.total      = total
        self.workers    = workers
        self.done       = 0          # completed (ok + skip + fail)
        self.ok         = 0
        self.skipped    = 0
        self.failed     = 0
        self.total_cost = 0.0
        self.total_kb   = 0.0
        self.start_time = time.monotonic()
        self._lock      = threading.Lock()
        self._inflight  = set()      # sprite ids currently being generated

    # -- internal helpers ---------------------------------------------------

    def _elapsed_str(self) -> str:
        s = int(time.monotonic() - self.start_time)
        h, rem = divmod(s, 3600)
        m, s   = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def _eta_str(self) -> str:
        elapsed = time.monotonic() - self.start_time
        if self.done == 0:
            return "--:--:--"
        rate        = self.done / elapsed          # sprites per second
        remaining   = self.total - self.done
        eta_seconds = int(remaining / rate) if rate > 0 else 0
        h, rem = divmod(eta_seconds, 3600)
        m, s   = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def _bar(self) -> str:
        pct  = self.done / max(self.total, 1)
        fill = int(pct * self.BAR_WIDTH)
        return "[" + "#" * fill + "-" * (self.BAR_WIDTH - fill) + "]"

    def _speed_str(self) -> str:
        elapsed = time.monotonic() - self.start_time
        if elapsed < 1 or self.ok == 0:
            return "-- /min"
        rate = (self.ok / elapsed) * 60
        return f"{rate:.1f}/min"

    # -- public API ---------------------------------------------------------

    def start_sprite(self, sprite_id: str):
        with self._lock:
            self._inflight.add(sprite_id)

    def finish(self, sprite_id: str, status: str, msg: str,
               cost: float = 0.0, size_kb: float = 0.0):
        with self._lock:
            self._inflight.discard(sprite_id)
            self.done += 1

            if status == "ok":
                self.ok         += 1
                self.total_cost += cost
                self.total_kb   += size_kb
                tag = "[OK]   "
            elif status == "skip":
                self.skipped += 1
                tag = "[SKIP] "
            else:
                self.failed += 1
                tag = "[FAIL] "

            pct      = 100 * self.done / max(self.total, 1)
            bar      = self._bar()
            elapsed  = self._elapsed_str()
            eta      = self._eta_str()
            speed    = self._speed_str()

            # Progress header line
            header = (
                f"  {bar} {self.done:>3}/{self.total}  {pct:5.1f}%"
                f"  elapsed {elapsed}  ETA {eta}  {speed}"
            )

            # Detail line
            if status == "ok":
                detail = f"  {tag} {sprite_id:<30}  {size_kb:5.1f}KB"
            elif status == "skip":
                detail = f"  {tag} {sprite_id:<30}  (skipped)"
            else:
                # Truncate long error messages for readability
                short_msg = msg if len(msg) <= 80 else msg[:77] + "..."
                detail = f"  {tag} {short_msg}"

            # In-flight line
            if self._inflight:
                inflight_str = ", ".join(sorted(self._inflight)[:5])
                if len(self._inflight) > 5:
                    inflight_str += f" +{len(self._inflight) - 5} more"
                inflight_line = f"  Generating : {inflight_str}"
            else:
                inflight_line = ""

            print(header)
            print(detail)
            if inflight_line:
                print(inflight_line)
            print()

    def print_summary(self):
        elapsed = time.monotonic() - self.start_time
        h, rem  = divmod(int(elapsed), 3600)
        m, s    = divmod(rem, 60)

        avg_time = (elapsed / self.ok) if self.ok else 0
        avg_kb   = (self.total_kb / self.ok) if self.ok else 0

        print("=" * 55)
        print("  DONE")
        print("=" * 55)
        print(f"  Generated : {self.ok}")
        print(f"  Skipped   : {self.skipped}")
        print(f"  Failed    : {self.failed}")
        print(f"  Total     : {self.done} / {self.total}")
        print(f"  Cost      : ${self.total_cost:.4f}")
        print(f"  Avg size  : {avg_kb:.1f}KB per sprite")
        print(f"  Avg time  : {avg_time:.0f}s per sprite")
        print(f"  Wall time : {h:02d}:{m:02d}:{s:02d}")
        print("=" * 55)
        if self.failed:
            print(f"  {self.failed} sprite(s) failed -- re-run to retry (already-done are skipped)")
            print("=" * 55)


# ---------------------------------------------------------------------------
# Single sprite generation (runs in thread pool)
# ---------------------------------------------------------------------------

def generate_sprite(sprite: dict, force: bool, progress: Progress,
                    style_img=None, use_bitforge: bool = False) -> None:
    out_path: Path = sprite["out_path"]
    sprite_id      = sprite["id"]

    if out_path.exists() and not force:
        progress.finish(sprite_id, "skip", "")
        return

    progress.start_sprite(sprite_id)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    client = _get_client()  # one client per thread, never shared

    RETRY_WAITS = [30, 60, 120]  # seconds to wait after each successive 429

    for attempt in range(len(RETRY_WAITS) + 1):
        try:
            if use_bitforge:
                kwargs = dict(
                    description=sprite["prompt"],
                    image_size=IMAGE_SIZE,
                    no_background=True,
                )
                if style_img is not None:
                    kwargs["style_image"] = style_img
                response = client.generate_image_bitforge(**kwargs)
            else:
                response = client.generate_image_pixflux(
                    description=sprite["prompt"],
                    negative_description=NEGATIVE_PROMPT,
                    image_size=IMAGE_SIZE,
                    no_background=True,
                    text_guidance_scale=8,
                )

            img = response.image.pil_image()

            # Upscale to 128x128 for Discord emoji (nearest-neighbour keeps pixel art crisp)
            img = img.resize((128, 128), Image.NEAREST)
            img.save(str(out_path), "PNG", optimize=True)

            size_kb = out_path.stat().st_size / 1024

            # Discord hard limit: 256KB per emoji
            if size_kb > 256:
                out_path.unlink()
                progress.finish(sprite_id, "fail",
                    f"{sprite_id} -- {size_kb:.1f}KB exceeds Discord 256KB limit")
                return

            cost = getattr(getattr(response, "usage", None), "usd", 0) or 0
            progress.finish(sprite_id, "ok", "", cost=cost, size_kb=size_kb)
            return  # success

        except Exception as exc:
            is_429 = "429" in str(exc)
            if is_429 and attempt < len(RETRY_WAITS):
                wait = RETRY_WAITS[attempt]
                print(f"  [429]  {sprite_id} -- rate limited, waiting {wait}s then retrying...")
                time.sleep(wait)
                continue
            progress.finish(sprite_id, "fail",
                f"{sprite_id} -- {type(exc).__name__}: {exc}")
            return


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run",   action="store_true")
    parser.add_argument("--only",      default="")
    parser.add_argument("--force",     action="store_true")
    parser.add_argument("--workers",   type=int, default=10)
    parser.add_argument("--limit",     type=int, default=0)
    parser.add_argument("--bitforge",  action="store_true",
                        help="Use Bitforge engine (faster, consistent style via --style)")
    parser.add_argument("--style",     default="",
                        help="Path to a PNG to use as Bitforge style reference "
                             "(default: assets/sprites/fish/minnow.png)")
    args = parser.parse_args()

    if not PROMPTS_FILE.exists():
        print(f"ERROR: prompts file not found: {PROMPTS_FILE}")
        sys.exit(1)

    sprites = parse_prompts(PROMPTS_FILE)

    if args.only:
        allowed = {c.strip().lower() for c in args.only.split(",")}
        sprites = [s for s in sprites if s["category"].lower() in allowed]

    if args.limit and args.limit > 0:
        sprites = sprites[:args.limit]

    if args.dry_run:
        if not sprites:
            print("No sprites matched filters.")
            print("Valid categories: fish, gear, consumables, materials, ui, achievements, titles")
            return
        col_w = max(len(s["id"]) for s in sprites) + 2
        for s in sprites:
            exists = "(exists)" if s["out_path"].exists() else ""
            print(f"  [{s['category']:<14}]  {s['id']:<{col_w}}  {exists}")
        print(f"\nDry run -- {len(sprites)} sprites total")
        already = sum(1 for s in sprites if s["out_path"].exists())
        print(f"Already done : {already}  |  To generate : {len(sprites) - already}")
        return

    if not sprites:
        print("No sprites matched filters.")
        print("Valid categories: fish, gear, consumables, materials, ui, achievements, titles")
        return

    # Group counts by category for the header
    from collections import Counter
    cat_counts = Counter(s["category"] for s in sprites)
    already_done = sum(1 for s in sprites if s["out_path"].exists() and not args.force)
    to_generate  = len(sprites) - already_done

    engine = "Bitforge" if args.bitforge else "Pixflux"

    print()
    print("=" * 55)
    print("  Fishing System Sprite Generator")
    print("=" * 55)
    print(f"  Engine         : {engine}")
    print(f"  Sprites total  : {len(sprites)}")
    print(f"  Already done   : {already_done}  (will skip)")
    print(f"  To generate    : {to_generate}")
    print(f"  Workers        : {args.workers}")
    print(f"  Output         : {OUT_DIR.relative_to(ROOT)}/")
    print()
    for cat, count in sorted(cat_counts.items()):
        done = sum(1 for s in sprites if s["category"] == cat and s["out_path"].exists() and not args.force)
        print(f"    {cat:<14}  {done:>3} done / {count:>3} total")
    print("=" * 55)
    print()

    # Load Bitforge style reference image
    style_img = None
    if args.bitforge:
        style_path = Path(args.style) if args.style else OUT_DIR / "fish" / "minnow.png"
        if style_path.exists():
            style_img = Image.open(str(style_path)).convert("RGBA")
            print(f"  Style ref      : {style_path.name}  ({style_path})")
        else:
            print(f"  Style ref      : not found ({style_path}) -- generating without style anchor")
        print()

    progress = Progress(total=len(sprites), workers=args.workers)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(generate_sprite, sprite, args.force, progress,
                        style_img, args.bitforge)
            for sprite in sprites
        ]
        for f in as_completed(futures):
            f.result()  # re-raise any unexpected exceptions

    progress.print_summary()

    if progress.failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
