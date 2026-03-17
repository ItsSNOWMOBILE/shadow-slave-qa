from __future__ import annotations

import asyncio
import functools
import json
import math
import re
import sqlite3
import discord
from datetime import timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple, Union, Any, Callable

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps
from discord import Interaction, Embed, Color

from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Async Utilities
# ────────────────────────────────────────────────────────────────────────────────

async def async_retry(
    func: Callable,
    *args: Any,
    retries: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: tuple = (discord.HTTPException, discord.DiscordServerError),
    **kwargs: Any
) -> Any:
    """
    Retries an awaitable function with exponential backoff.
    Specifically targets 5xx Discord errors and other transient issues.
    """
    last_exception = None
    current_delay = delay
    for attempt in range(retries):
        try:
            return await func(*args, **kwargs)
        except exceptions as e:
            last_exception = e
            # Retry on 5xx errors or if specifically DiscordServerError
            is_server_error = isinstance(e, discord.DiscordServerError)
            is_5xx = isinstance(e, discord.HTTPException) and 500 <= e.status < 600
            
            if (is_server_error or is_5xx) and attempt < retries - 1:
                await asyncio.sleep(current_delay)
                current_delay *= backoff
                continue
            raise e
    if last_exception:
        raise last_exception

# ────────────────────────────────────────────────────────────────────────────────
# Constants & Configuration
# ────────────────────────────────────────────────────────────────────────────────

GUILD_ID = config.get("guild_id", 982182985862377522)
DB_PATH = config.get("database_path", "data/tickets.db")
XP_DB_PATH = config.get("xp_database_path", "data/xp.db")
BOT_OWNER_ID = config.get("owner_id", 1125935493029310595)

# ────────────────────────────────────────────────────────────────────────────────
# Role Helper
# ────────────────────────────────────────────────────────────────────────────────

def get_role_id(key: str) -> int:
    """
    Fetches a role ID from the config. 
    Returns 0 if not found (safe integer for comparisons).
    """
    rid = config.get_role_id(key)
    return rid if rid else 0

# ────────────────────────────────────────────────────────────────────────────────
# JSON Helpers
# ────────────────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _load_json_cached(path: str) -> tuple:
    """
    Cache the parsed JSON to reduce disk I/O. 
    Returns a tuple of JSON strings to ensure immutability for lru_cache.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return tuple(json.dumps(row, sort_keys=True) for row in data)
    except FileNotFoundError:
        return tuple()

def _load_json_as_list(path: str) -> list[dict]:
    """Rehydrates cached JSON strings back into a fresh list of dicts."""
    return [json.loads(s) for s in _load_json_cached(path)]

def get_item_names_from_json(items_path: str = "items.json") -> list[str]:
    items = _load_json_as_list(items_path)
    return [item.get("name", "") for item in items]

# ────────────────────────────────────────────────────────────────────────────────
# Database Helpers (SQLite)
# ────────────────────────────────────────────────────────────────────────────────

def connect_to_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    return sqlite3.connect(db_path)

def setup_database(db_path: str = DB_PATH) -> None:
    """Initializes the aliases table."""
    with sqlite3.connect(db_path) as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS aliases (
                user_id TEXT PRIMARY KEY,
                alias   TEXT COLLATE NOCASE UNIQUE,
                wins    INTEGER NOT NULL DEFAULT 0,
                losses  INTEGER NOT NULL DEFAULT 0,
                streak  INTEGER NOT NULL DEFAULT 0
            )
        """)
        cur.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_aliases_alias_nocase ON aliases(alias)"
        )

def update_or_insert_alias(user_id: str, alias: str, db_path: str = DB_PATH) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            INSERT INTO aliases (user_id, alias)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET alias=excluded.alias
        """, (user_id, alias))

def user_has_alias(user_id: str, db_path: str = DB_PATH) -> bool:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT 1 FROM aliases WHERE user_id = ? LIMIT 1", (user_id,)).fetchone()
    return row is not None

def is_alias_taken(alias: str, db_path: str = DB_PATH) -> bool:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT 1 FROM aliases WHERE alias = ? COLLATE NOCASE LIMIT 1", (alias,)).fetchone()
    return row is not None

def get_user_alias(user_id: str, db_path: str = DB_PATH) -> Optional[str]:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT alias FROM aliases WHERE user_id = ?", (user_id,)).fetchone()
    return row[0] if row else None

def get_user_stats(user_id: str, db_path: str = DB_PATH) -> tuple[int, int, int]:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT wins, losses, streak FROM aliases WHERE user_id = ?", (user_id,)).fetchone()
    return row if row else (0, 0, 0)

def update_stats(user_id: str, *, delta_wins: int = 0, delta_losses: int = 0, set_streak: Optional[int] = None, db_path: str = DB_PATH) -> None:
    with sqlite3.connect(db_path) as conn:
        cur = conn.cursor()
        # Ensure row exists
        cur.execute("INSERT OR IGNORE INTO aliases (user_id) VALUES (?)", (user_id,))
        
        if set_streak is None:
            cur.execute(
                "UPDATE aliases SET wins = wins + ?, losses = losses + ? WHERE user_id = ?",
                (delta_wins, delta_losses, user_id)
            )
        else:
            cur.execute("""
                UPDATE aliases
                SET wins = wins + ?, losses = losses + ?, streak = ?
                WHERE user_id = ?
            """, (delta_wins, delta_losses, set_streak, user_id))

def update_stats_for_win(user_id: str, db_path: str = DB_PATH) -> None:
    wins, losses, streak = get_user_stats(user_id, db_path=db_path)
    update_stats(user_id, delta_wins=1, set_streak=streak + 1, db_path=db_path)

def update_stats_for_loss(user_id: str, db_path: str = DB_PATH) -> None:
    update_stats(user_id, delta_losses=1, set_streak=0, db_path=db_path)

# ────────────────────────────────────────────────────────────────────────────────
# Inventory & Stats Logic
# ────────────────────────────────────────────────────────────────────────────────

def get_players_aspect(db_path: str, user_id: str) -> Optional[str]:
    with sqlite3.connect(db_path) as conn:
        # Check if table exists to prevent crashes on fresh DBs
        try:
            row = conn.execute("SELECT aspect_name FROM user_aspects WHERE user_id = ?", (user_id,)).fetchone()
            return row[0] if row else None
        except sqlite3.OperationalError:
            return None

def get_player_stats(db_path: str, user_id: str, items_file_path: str) -> dict:
    """Compute effective player stats from aspect + inventory items."""
    player_aspect = get_players_aspect(db_path, user_id)
    item_ids = []

    with sqlite3.connect(db_path) as conn:
        try:
            rows = conn.execute("SELECT item_id FROM inventory WHERE user_id = ?", (user_id,)).fetchall()
            item_ids = [row[0] for row in rows]
        except sqlite3.OperationalError:
            pass # Inventory table might not exist yet

    items_data = _load_json_as_list(items_file_path)
    by_name = {it.get("name"): it for it in items_data}
    by_id = {it.get("item_id"): it for it in items_data}

    stats = {"strength": 10, "stamina": 10, "armor": 10}

    # Aspect bonuses
    if player_aspect and player_aspect in by_name:
        aspect = by_name[player_aspect]
        stats["strength"] += aspect.get("strength", 0)
        stats["stamina"] += aspect.get("stamina", 0)
        stats["armor"] += aspect.get("armor", 0)

    # Inventory bonuses
    for iid in item_ids:
        inv_item = by_id.get(iid)
        if not inv_item:
            continue
        stats["strength"] += inv_item.get("strength", 0)
        stats["stamina"] += inv_item.get("stamina", 0)
        stats["armor"] += inv_item.get("armor", 0)

    return stats

def calculate_extra_armor(total_stats: int) -> int:
    return max(0, (total_stats - 50) // 10)

def remove_user_item(user_id: str, item_id: str, db_path: str = XP_DB_PATH) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM inventory WHERE user_id = ? AND item_id = ?", (user_id, item_id))

# ────────────────────────────────────────────────────────────────────────────────
# Permission Guards
# ────────────────────────────────────────────────────────────────────────────────

def _in_guild(interaction: Interaction) -> bool:
    return bool(interaction.guild) and interaction.guild.id == GUILD_ID

async def _guard(
    interaction: Interaction,
    allowed_roles: Sequence[int],
    *,
    allow_admin: bool = True,
    extra_user_ids: Sequence[int] = (BOT_OWNER_ID,),
    access_label: str = "authorized roles",
    quiet: bool = False,
) -> bool:
    """Shared gatekeeper for commands."""
    if not _in_guild(interaction):
        if not quiet:
            await interaction.response.send_message("This command is restricted to the specific Guild.", ephemeral=True)
        return False

    user = interaction.user
    # Admin / Owner Bypass
    if allow_admin and (user.guild_permissions.administrator or user.id in extra_user_ids):
        return True

    # Role Check
    user_role_ids = {r.id for r in getattr(user, "roles", [])}
    if any(rid in user_role_ids for rid in allowed_roles):
        return True

    # Failure Message
    role_mentions = []
    for rid in allowed_roles:
        role = interaction.guild.get_role(rid)
        if role:
            role_mentions.append(role.mention)
    
    access_text = ", ".join(role_mentions) or f"**{access_label}**"
    if not quiet:
        embed = Embed(
            title="<:warn:1310784890870169651> Permission Denied",
            description=f"You do not have permission to use this command.\n\n**Required:** {access_text}",
            color=Color.dark_red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
    return False

# --- Specific Role Guards ---

async def is_mod(interaction: Interaction) -> bool:
    return await _guard(interaction, [get_role_id("mod"), get_role_id("mod2")], access_label="Moderators")

async def can_dm(interaction: Interaction) -> bool:
    return await _guard(
        interaction,
        [get_role_id("mod"), get_role_id("mod2"), get_role_id("specialist"), get_role_id("senior_staff")],
        access_label="Moderators & Specialists",
    )

async def is_specialist(interaction: Interaction) -> bool:
    return await _guard(interaction, [get_role_id("specialist")], access_label="Specialists")

async def is_ticketmaster(interaction: Interaction) -> bool:
    return await _guard(interaction, [get_role_id("ticket_master"), get_role_id("ticketmaster_trial")], access_label="Ticket Masters")

async def is_eman(interaction: Interaction) -> bool:
    return await _guard(interaction, [get_role_id("eman")], access_label="Eman")

async def is_staff(interaction: Interaction, quiet: bool = False) -> bool:
    # Includes standard staff + specific "On Duty" role if configured
    roles = [
        get_role_id("eman"), get_role_id("ticket_master"), get_role_id("mod"),
        get_role_id("senior_staff"), get_role_id("specialist"), get_role_id("mod2"),
        get_role_id("fanart_mod"), get_role_id("reddit_mod"), get_role_id("fanart_mod_trial"),
        get_role_id("ticketmaster_trial"), get_role_id("mod_trial"), get_role_id("reddit_trial"),
        1301644329231581235 # Hardcoded "On Duty" role from original code
    ]
    return await _guard(interaction, roles, access_label="Staff Members", quiet=quiet)

async def is_staff_or_guide(interaction: Interaction, quiet: bool = False) -> bool:
    roles = [
        get_role_id("eman"), get_role_id("ticket_master"), get_role_id("mod"),
        get_role_id("senior_staff"), get_role_id("specialist"), get_role_id("mod2"),
        get_role_id("fanart_mod"), get_role_id("reddit_mod"), get_role_id("fanart_mod_trial"),
        get_role_id("ticketmaster_trial"), get_role_id("mod_trial"), get_role_id("reddit_trial"),
        get_role_id("guide")
    ]
    return await _guard(interaction, roles, access_label="Staff & Guides", quiet=quiet)

async def is_sstaff(interaction: Interaction) -> bool:
    return await _guard(interaction, [get_role_id("senior_staff")], access_label="Senior Staff")

async def is_fstaff(interaction: Interaction) -> bool:
    return await _guard(interaction, [get_role_id("senior_staff"), get_role_id("fanart_mod")], access_label="Senior Staff & Fanart Mods")

async def is_hstaff(interaction: Interaction) -> bool:
    """Checks for High Staff: Mods, Senior Staff, and Server Architects (Eman)."""
    roles = [
        get_role_id("mod"), get_role_id("mod2"),
        get_role_id("senior_staff"), get_role_id("eman")
    ]
    return await _guard(interaction, roles, access_label="High Staff (Mods, Senior Staff, Architects)")

# ────────────────────────────────────────────────────────────────────────────────
# Imaging Utilities
# ────────────────────────────────────────────────────────────────────────────────

def _load_font(font_path: str, size: int) -> Union[ImageFont.FreeTypeFont, ImageFont.ImageFont]:
    try:
        if font_path and Path(font_path).is_file():
            return ImageFont.truetype(font_path, size)
    except Exception:
        pass
    return ImageFont.load_default()

def create_level_image(avatar_url: str, level: int, role_color: Tuple[int, int, int]) -> BytesIO:
    """Generates a transparent level-up PNG."""
    width, height = 600, 120
    box_color = (44, 48, 51, 128)
    text_color = (240, 240, 240, 255)

    base = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base, "RGBA")

    # Fetch Avatar
    try:
        r = requests.get(avatar_url, timeout=5)
        r.raise_for_status()
        avatar = Image.open(BytesIO(r.content)).convert("RGBA")
    except Exception:
        avatar = Image.new("RGBA", (128, 128), (127, 127, 127, 255))

    ring_diam = 100
    ring_thickness = 5
    avatar_size = ring_diam - (ring_thickness * 2)
    center_x, center_y = 80, height // 2

    # Draw Logic (Upscaled for AA)
    scale = 4
    box_left, box_right = center_x, 300
    box_top = center_y - (ring_diam // 2) + 5
    box_bottom = center_y + (ring_diam // 2) - 5

    # Box
    box_layer = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
    ImageDraw.Draw(box_layer).rectangle(
        [box_left * scale, box_top * scale, box_right * scale, box_bottom * scale],
        fill=box_color
    )
    base.alpha_composite(box_layer.resize((width, height), Image.LANCZOS))

    # Ring
    ring_layer = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
    rc = (ring_diam // 2) * scale
    cx, cy = center_x * scale, center_y * scale
    ImageDraw.Draw(ring_layer).ellipse(
        [cx - rc, cy - rc, cx + rc, cy + rc],
        outline=role_color, width=ring_thickness * scale
    )
    base.alpha_composite(ring_layer.resize((width, height), Image.LANCZOS))

    # Avatar Mask
    avatar = avatar.resize((avatar_size, avatar_size), Image.LANCZOS)
    mask = Image.new("L", (avatar_size, avatar_size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
    
    ax, ay = center_x - (avatar_size // 2), center_y - (avatar_size // 2)
    base.paste(avatar, (ax, ay), mask)

    # Text
    font = _load_font("assets/font.ttf", 34)
    draw.text((box_left + 60, center_y - 20), f"level {level}", font=font, fill=text_color)

    out = BytesIO()
    base.save(out, format="PNG")
    out.seek(0)
    return out

def generate_card(
    background_path: str,
    avatar_path: str, # Local path or URL handled before calling
    username: str,
    rank: Union[int, str],
    level: Union[int, str],
    experience: int,
    max_experience: int,
    return_bytes: bool = False,
    prestige: int = 0,
) -> Union[BytesIO, Image.Image]:
    """Generates a Rank Card."""
    CARD_WIDTH, CARD_HEIGHT = 1400, 319
    font_path = "assets/font.ttf"

    # Background
    try:
        bg = Image.open(background_path).convert("RGBA")
    except Exception:
        bg = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (30, 30, 30, 255))
    
    bg = ImageOps.fit(bg, (CARD_WIDTH, CARD_HEIGHT), method=Image.LANCZOS, centering=(0.5, 0.5))
    
    # Overlay
    overlay = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (0, 0, 0, 150))
    bg.alpha_composite(overlay)
    draw = ImageDraw.Draw(bg, "RGBA")

    # Fonts
    font_user = _load_font(font_path, 80)
    font_info = _load_font(font_path, 45)
    font_exp  = _load_font(font_path, 35)

    # Coords
    avatar_size = 200
    avatar_x, avatar_y = 50, 50
    text_x = avatar_x + avatar_size + 50
    progress_x, progress_y = text_x, 250
    progress_w, progress_h = 700, 50

    # Avatar
    try:
        avatar = Image.open(avatar_path).convert("RGBA")
    except Exception:
        avatar = Image.new("RGBA", (200, 200), (100, 100, 100, 255))

    mask = Image.new("L", (avatar_size, avatar_size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
    avatar = ImageOps.fit(avatar, (avatar_size, avatar_size), centering=(0.5, 0.5))
    avatar.putalpha(mask)

    # Borders
    circle_thick = 5
    border_img = Image.new("RGBA", (avatar_size + circle_thick*2, avatar_size + circle_thick*2), (0,0,0,0))
    bdraw = ImageDraw.Draw(border_img)
    bdraw.ellipse((0, 0, border_img.width, border_img.height), fill=(255,255,255,255))
    bdraw.ellipse((circle_thick, circle_thick, border_img.width-circle_thick, border_img.height-circle_thick), fill=(0,0,0,0))
    bg.paste(border_img, (avatar_x - circle_thick, avatar_y - circle_thick), border_img)

    # Dotted Border (Replaced numpy with math)
    dotted_thick = 3
    dotted_offset = 20
    full_size = avatar_size + (dotted_offset * 2)
    dotted_layer = Image.new("RGBA", (full_size, full_size), (0, 0, 0, 0))
    ddraw = ImageDraw.Draw(dotted_layer)
    
    cx, cy = full_size // 2, full_size // 2
    radius = (avatar_size / 2 + 10) * 1.1
    
    for angle in range(0, 360, 10):
        rad = math.radians(angle)
        dx = int(cx + radius * math.cos(rad))
        dy = int(cy + radius * math.sin(rad))
        ddraw.ellipse(
            (dx - dotted_thick, dy - dotted_thick, dx + dotted_thick, dy + dotted_thick),
            fill="white"
        )
    
    bg.paste(dotted_layer, (avatar_x - dotted_offset + circle_thick, avatar_y - dotted_offset + circle_thick), dotted_layer)
    bg.paste(avatar, (avatar_x, avatar_y), avatar)

    # Text & Progress
    draw.text((text_x, avatar_y), username, font=font_user, fill="white")
    
    # Prestige Stars
    rank_text = f"Rank {rank}"
    if prestige > 0:
        stars = "⭐" * prestige
        rank_text += f"  {stars}"
        
    draw.text((text_x, 160), f"{rank_text}  |  Level {level}", font=font_info, fill="white")

    # Bar
    draw.rounded_rectangle([progress_x, progress_y, progress_x+progress_w, progress_y+progress_h], radius=25, fill="white")
    if max_experience > 0:
        ratio = max(0.0, min(1.0, experience / max_experience))
        fill_w = int(progress_w * ratio)
        if fill_w > 0:
            fill_layer = Image.new("RGBA", (fill_w, progress_h), "#d9534f")
            mask_bar = Image.new("L", (progress_w, progress_h), 0)
            ImageDraw.Draw(mask_bar).rounded_rectangle((0, 0, progress_w, progress_h), radius=25, fill=255)
            bg.paste(fill_layer, (progress_x, progress_y), mask_bar.crop((0,0, fill_w, progress_h)))

    # XP Text
    xp_str = f"{experience:,} / {max_experience:,} XP"
    bbox = draw.textbbox((0, 0), xp_str, font=font_exp)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((progress_x + (progress_w - tw)/2, progress_y + (progress_h - th)/2 - 2), xp_str, font=font_exp, fill="black")

    if return_bytes:
        out = BytesIO()
        bg.save(out, format="PNG")
        out.seek(0)
        return out
    return bg

# ────────────────────────────────────────────────────────────────────────────────
# ANSI Color Helpers
# ────────────────────────────────────────────────────────────────────────────────

class Colors:
    ESCAPE = "\u001b"
    RESET = "\u001b[0m"
    
    # Foreground
    GRAY, RED, GREEN, YELLOW = "\u001b[30m", "\u001b[31m", "\u001b[32m", "\u001b[33m"
    BLUE, PINK, CYAN, WHITE  = "\u001b[34m", "\u001b[35m", "\u001b[36m", "\u001b[37m"
    
    # Style
    BOLD, UNDERLINE = "\u001b[1m", "\u001b[4m"

    @classmethod
    def format(cls, text: str, color: str = "", style: str = "") -> str:
        return f"{style}{color}{text}{cls.RESET}"

    @classmethod
    def red(cls, text: str) -> str: return cls.format(text, cls.RED)
    @classmethod
    def green(cls, text: str) -> str: return cls.format(text, cls.GREEN)
    @classmethod
    def yellow(cls, text: str) -> str: return cls.format(text, cls.YELLOW)
    @classmethod
    def blue(cls, text: str) -> str: return cls.format(text, cls.BLUE)
    @classmethod
    def pink(cls, text: str) -> str: return cls.format(text, cls.PINK)
    @classmethod
    def cyan(cls, text: str) -> str: return cls.format(text, cls.CYAN)
    @classmethod
    def gray(cls, text: str) -> str: return cls.format(text, cls.GRAY)
    @classmethod
    def bold(cls, text: str) -> str: return cls.format(text, style=cls.BOLD)

# ────────────────────────────────────────────────────────────────────────────────
# Time Helper
# ────────────────────────────────────────────────────────────────────────────────

def parse_duration(duration_str: str) -> Optional[timedelta]:
    """
    Parses a string like '1d 2h 30m' into a timedelta.
    Supports w, d, h, m, s.
    Returns None if invalid.
    """
    if not duration_str:
        return None
    
    # Check for "permanent" or "indefinite" - though timeouts have max 28 days limit in Discord
    if duration_str.lower() in ["perm", "permanent", "indefinite", "inf"]:
        return timedelta(days=28) # Max discord timeout is 28 days
        
    regex = re.compile(r'(\d+)\s*([wdhms])', re.IGNORECASE)
    matches = regex.findall(duration_str)
    
    if not matches:
        return None
        
    total_seconds = 0
    for value, unit in matches:
        val = int(value)
        u = unit.lower()
        if u == 'w': total_seconds += val * 7 * 24 * 3600
        elif u == 'd': total_seconds += val * 24 * 3600
        elif u == 'h': total_seconds += val * 3600
        elif u == 'm': total_seconds += val * 60
        elif u == 's': total_seconds += val
        
    if total_seconds == 0:
        return None
        
    return timedelta(seconds=total_seconds)