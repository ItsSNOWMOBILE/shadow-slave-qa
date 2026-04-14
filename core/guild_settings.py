"""
core/guild_settings.py
Per-guild configuration stored in SQLite with an in-memory cache.

Resolution order for any lookup:
  1. Cache (populated from DB)
  2. Database row for that guild
  3. config.json global defaults   ← home server keeps working with zero setup
  4. Hardcoded fallback / None
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import aiosqlite

from core.config import config as global_config

DB_PATH = Path("data/guild_settings.db")

# ── Configurable role keys (key → human label) ────────────────────────────────
ROLE_KEYS: dict[str, str] = {
    "mod":                "Primary Moderator",
    "mod2":               "Secondary Moderator",
    "senior_staff":       "Senior Staff",
    "specialist":         "Bot Specialist",
    "ticket_master":      "Ticket Master",
    "ticketmaster_trial": "Ticket Master Trial",
    "mod_trial":          "Moderator Trial",
    "eman":               "Server Architect",
    "fanart_mod":         "Fanart Moderator",
    "fanart_mod_trial":   "Fanart Mod Trial",
    "reddit_mod":         "Reddit Moderator",
    "reddit_trial":       "Reddit Trial",
    "guide":              "Guild Guide",
    "on_duty":            "On Duty",
    # Extended roles
    "admin":              "Server Administrator",
    "owner":              "Server Owner/Founder",
    "art_team":           "Art Team",
    "artist":             "Fanart Artist",
    "showcase_ping":      "Showcase Announcement Ping",
    "webnovel_notify":    "Webnovel Notification Role",
    # Verification & Jail
    "unverified":         "Unverified Member",
    "verified":           "Verified Member",
    "jail":               "Jail / Muted",
}

# ── Configurable channel keys ─────────────────────────────────────────────────
CHANNEL_KEYS: dict[str, str] = {
    "levelup":               "Level-Up Announcements",
    "mod_log":               "Moderation Log",
    "ticket_log":            "Ticket Log",
    "admin_log":             "Admin Log",
    "welcome":               "Welcome Messages",
    "verify":                "Verification Prompt",
    "link_log":              "Link AutoMod Log",
    "attachment_storage":    "Attachment Storage",
    "starboard":             "Starboard / Gallery",
    "report":                "Report Channel",
    # Extended channels
    "fanart_submit":         "Fanart Submission Channel",
    "showcase_thread":       "Fanart Showcase Thread (10+ Stars)",
    "showcase_member_thread":"Fanart Showcase Member Thread",
    "showcase":              "Top Fanart Showcase (75+ Stars)",
    "webnovel_notify":       "Webnovel Notifications",
    "mordret":               "Mordret Kill Channel",
    "mordret_category":      "Mordret Category (for thread creation)",
    "media_only":            "Media-Only Channel",
    # Extended channels
    "image_result":          "Image Analysis Results",
    "flow_target":           "Flow Monitor Target",
    "suggestion":            "Feature Suggestions",
    "invite_log":            "Invite Moderation Log",
    "thread_log":            "Thread Management Log",
    "message_delete_log":    "Message Deletion Log",
    "ticket_parent":         "Ticket Category (Parent)",
    "gallery":               "Gallery Channel",
    "admin_mirror":          "Admin Mirror Channel",
    "reddit_forum":          "Reddit Mirror Forum Channel",
    "reddit_modmail":        "Reddit Mirror Modmail Channel",
}


class GuildSettings:
    """
    Per-guild key-value config. Keys are arbitrary strings; role/channel
    values are stored and returned as integers (snowflake IDs).
    """

    # guild_id (int) → {key: value}
    _cache: dict[int, dict[str, Any]] = {}

    # ── Setup ─────────────────────────────────────────────────────────────────

    @classmethod
    async def init(cls) -> None:
        """Create tables and indexes. Call once at bot startup."""
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("""
                CREATE TABLE IF NOT EXISTS guild_config (
                    guild_id TEXT NOT NULL,
                    key      TEXT NOT NULL,
                    value    TEXT NOT NULL,
                    PRIMARY KEY (guild_id, key)
                )
            """)
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_gc_guild ON guild_config(guild_id)"
            )
            await db.commit()

    # ── Internal helpers ──────────────────────────────────────────────────────

    @classmethod
    async def _load(cls, guild_id: int) -> dict[str, Any]:
        """Load all settings for a guild from the database."""
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT key, value FROM guild_config WHERE guild_id = ?",
                (str(guild_id),),
            ) as cursor:
                rows = await cursor.fetchall()
        return {k: (int(v) if v.isdigit() else v) for k, v in rows}

    @classmethod
    async def _guild_cache(cls, guild_id: int) -> dict[str, Any]:
        """Return (and populate) the in-memory cache for a guild."""
        if guild_id not in cls._cache:
            cls._cache[guild_id] = await cls._load(guild_id)
        return cls._cache[guild_id]

    # ── Public read API ───────────────────────────────────────────────────────

    @classmethod
    async def get(cls, guild_id: int, key: str, default: Any = None) -> Any:
        """Get any config value for a guild, returning *default* if unset."""
        cache = await cls._guild_cache(guild_id)
        return cache.get(key, default)

    @classmethod
    async def get_role(cls, guild_id: int, role_key: str) -> int:
        """
        Get a role ID for *role_key* (e.g. ``"mod"``, ``"on_duty"``).

        Resolution:
        1. Guild-specific value from DB/cache (stored as ``role_<key>``)
        2. config.json ``roles`` section (home-server fallback)
        3. 0
        """
        cache = await cls._guild_cache(guild_id)
        stored = cache.get(f"role_{role_key}")
        if stored:
            return int(stored)
        return global_config.get_role_id(role_key) or 0

    @classmethod
    async def get_channel(cls, guild_id: int, channel_key: str) -> Optional[int]:
        """
        Get a channel ID for *channel_key* (e.g. ``"levelup"``).

        Resolution:
        1. Guild-specific value from DB/cache (stored as ``channel_<key>``)
        2. config.json ``channels`` section (home-server fallback)
        3. None
        """
        cache = await cls._guild_cache(guild_id)
        stored = cache.get(f"channel_{channel_key}")
        if stored:
            return int(stored)
        try:
            return global_config.get_channel_id(channel_key)
        except Exception:
            return None

    @classmethod
    async def all_for_guild(cls, guild_id: int) -> dict[str, Any]:
        """Return a copy of all DB-stored settings for a guild."""
        return dict(await cls._guild_cache(guild_id))

    # ── Public write API ──────────────────────────────────────────────────────

    @classmethod
    async def set(cls, guild_id: int, key: str, value: Any) -> None:
        """Persist *value* for *key* and update the in-memory cache."""
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                """
                INSERT INTO guild_config (guild_id, key, value) VALUES (?, ?, ?)
                ON CONFLICT(guild_id, key) DO UPDATE SET value = excluded.value
                """,
                (str(guild_id), key, str(value)),
            )
            await db.commit()
        cache = await cls._guild_cache(guild_id)
        cache[key] = value

    @classmethod
    async def delete(cls, guild_id: int, key: str) -> None:
        """Remove a specific setting (reverts to default on next lookup)."""
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "DELETE FROM guild_config WHERE guild_id = ? AND key = ?",
                (str(guild_id), key),
            )
            await db.commit()
        cache = await cls._guild_cache(guild_id)
        cache.pop(key, None)

    @classmethod
    def invalidate(cls, guild_id: int) -> None:
        """Evict a guild from the cache (forces a DB re-read next access)."""
        cls._cache.pop(guild_id, None)
