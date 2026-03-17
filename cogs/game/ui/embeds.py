import math
import discord
from discord.ext import commands

# Aesthetic constants
COLOR_NQSC = discord.Colour.from_rgb(180, 170, 140)
COLOR_SHORE = discord.Colour.from_rgb(160, 20, 40)
COLOR_DREAMSCAPE = discord.Colour.from_rgb(20, 160, 140)
COLOR_DEFAULT = discord.Colour.from_rgb(40, 40, 60)

EMOJI_SHARD = "💠"
EMOJI_HP = "❤️"
EMOJI_RANK = "🜲"   # stylized alchemy-ish symbol
EMOJI_ASPECT = "☽"
EMOJI_ECHO = "✦"

def progress_bar(current: int, maximum: int, width: int = 16) -> str:
    current = max(0, min(current, maximum))
    filled = int((current / maximum) * width) if maximum > 0 else 0
    return "▓" * filled + "░" * (width - filled)

def zone_color(zone: str) -> discord.Colour:
    z = (zone or "").lower()
    if "forgotten" in z or "shore" in z:
        return COLOR_SHORE
    if "dreamscape" in z:
        return COLOR_DREAMSCAPE
    if "nqsc" in z:
        return COLOR_NQSC
    return COLOR_DEFAULT

def profile_embed(*, user_name: str, avatar_url: str, rank: str, shards: int,
                  core_progress: int, next_threshold: int | None, location: str,
                  aspect_name: str | None, hp: int = 100, max_hp: int = 100) -> discord.Embed:
    color = zone_color(location)
    emb = discord.Embed(
        title=f"{user_name}",
        description=f"{EMOJI_RANK} **Rank:** {rank}   •   **Zone:** `{location}`",
        color=color
    )
    if avatar_url:
        emb.set_thumbnail(url=avatar_url)

    # HP
    emb.add_field(
        name=f"{EMOJI_HP} Vitality",
        value=f"`{hp}/{max_hp}`\n{progress_bar(hp, max_hp)}",
        inline=True
    )

    # Shards / Core Saturation
    if next_threshold is None:
        core_txt = "Core at apex"
        core_bar = progress_bar(1, 1)
    else:
        core_txt = f"{core_progress}/{next_threshold}"
        core_bar = progress_bar(core_progress, next_threshold)

    emb.add_field(
        name=f"{EMOJI_SHARD} Shards / Core",
        value=f"`{shards}` shards\nCore: `{core_txt}`\n{core_bar}",
        inline=True
    )

    # Aspect
    emb.add_field(
        name=f"{EMOJI_ASPECT} Aspect",
        value=aspect_name or "*Unawakened*",
        inline=False
    )
    return emb

def setup(bot: commands.Bot):
    pass
