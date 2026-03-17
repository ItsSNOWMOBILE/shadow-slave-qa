"""db_social.py — DB helpers for enchantments, challenges, tournaments, gifting, crew wars."""

import random
import time
from pathlib import Path

import aiosqlite

DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "fishing.db"


# ---------------------------------------------------------------------------
# Enchantments
# ---------------------------------------------------------------------------

async def get_enchantments(user_id: str) -> dict[str, dict]:
    """Return {slot: {bonus_type, bonus_value, level}} for all enchanted slots."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_enchantments WHERE user_id=?", (user_id,)
        )).fetchall()
        return {r["slot"]: dict(r) for r in rows}


async def set_enchantment(user_id: str, slot: str, bonus_type: str,
                          bonus_value: float, level: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO fishing_enchantments
                (user_id, slot, bonus_type, bonus_value, level)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, slot, bonus_type, bonus_value, level))
        await db.commit()


async def clear_enchantment(user_id: str, slot: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM fishing_enchantments WHERE user_id=? AND slot=?",
            (user_id, slot)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Gifting
# ---------------------------------------------------------------------------

async def gift_coins(from_id: str, to_id: str, amount: int) -> bool:
    """Transfer coins between players. Returns False if sender can't afford it."""
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT coins FROM fishing_profile WHERE user_id=?", (from_id,)
        )).fetchone()
        if not row or row[0] < amount:
            return False
        await db.execute(
            "UPDATE fishing_profile SET coins=coins-? WHERE user_id=?", (amount, from_id)
        )
        await db.execute(
            "UPDATE fishing_profile SET coins=coins+? WHERE user_id=?", (amount, to_id)
        )
        await db.commit()
        return True


# ---------------------------------------------------------------------------
# 1v1 Challenges
# ---------------------------------------------------------------------------

async def create_challenge(challenge_id: str, challenger_id: str,
                            challenged_id: str, stakes: int,
                            channel_id: str) -> None:
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        # Escrow challenger's stake immediately
        await db.execute(
            "UPDATE fishing_profile SET coins=coins-? WHERE user_id=?",
            (stakes, challenger_id)
        )
        await db.execute("""
            INSERT INTO fishing_challenges
                (challenge_id, challenger_id, challenged_id, stakes, status,
                 created_at, expires_at, channel_id)
            VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)
        """, (challenge_id, challenger_id, challenged_id, stakes,
              now, now + 600, channel_id))
        await db.commit()


async def get_challenge(challenge_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_challenges WHERE challenge_id=?", (challenge_id,)
        )).fetchone()
        return dict(row) if row else None


async def get_pending_challenge_for(user_id: str) -> dict | None:
    """Return the most recent pending challenge where user_id is the challenged party."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute("""
            SELECT * FROM fishing_challenges
            WHERE challenged_id=? AND status='pending' AND expires_at>?
            ORDER BY created_at DESC LIMIT 1
        """, (user_id, time.time()))).fetchone()
        return dict(row) if row else None


async def get_active_challenge_for(user_id: str) -> dict | None:
    """Return active challenge where user is either player."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute("""
            SELECT * FROM fishing_challenges
            WHERE (challenger_id=? OR challenged_id=?) AND status='active' AND expires_at>?
            ORDER BY created_at DESC LIMIT 1
        """, (user_id, user_id, time.time()))).fetchone()
        return dict(row) if row else None


async def accept_challenge(challenge_id: str, challenged_id: str, stakes: int) -> None:
    """Escrow challenged party's stake and mark active."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_profile SET coins=coins-? WHERE user_id=?",
            (stakes, challenged_id)
        )
        await db.execute(
            "UPDATE fishing_challenges SET status='active' WHERE challenge_id=?",
            (challenge_id,)
        )
        await db.commit()


async def decline_challenge(challenge_id: str, challenger_id: str, stakes: int) -> None:
    """Refund challenger's stake and mark declined."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_profile SET coins=coins+? WHERE user_id=?",
            (stakes, challenger_id)
        )
        await db.execute(
            "UPDATE fishing_challenges SET status='declined' WHERE challenge_id=?",
            (challenge_id,)
        )
        await db.commit()


async def expire_challenges() -> None:
    """Refund pending expired challenges."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute("""
            SELECT * FROM fishing_challenges
            WHERE status='pending' AND expires_at<?
        """, (time.time(),))).fetchall()
        for r in rows:
            await db.execute(
                "UPDATE fishing_profile SET coins=coins+? WHERE user_id=?",
                (r["stakes"], r["challenger_id"])
            )
            await db.execute(
                "UPDATE fishing_challenges SET status='expired' WHERE challenge_id=?",
                (r["challenge_id"],)
            )
        await db.commit()


async def add_challenge_cast(challenge_id: str, user_id: str, cast_num: int,
                              fish_id: str | None, weight: float, escaped: bool) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO fishing_challenge_casts
                (challenge_id, user_id, cast_num, fish_id, weight, escaped)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (challenge_id, user_id, cast_num, fish_id, weight, int(escaped)))
        await db.commit()


async def get_challenge_casts(challenge_id: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_challenge_casts WHERE challenge_id=? ORDER BY user_id, cast_num",
            (challenge_id,)
        )).fetchall()
        return [dict(r) for r in rows]


async def resolve_challenge(challenge_id: str, winner_id: str | None,
                             total_pot: int) -> None:
    """Award pot to winner (or split if draw). Mark completed."""
    async with aiosqlite.connect(DB_PATH) as db:
        if winner_id:
            await db.execute(
                "UPDATE fishing_profile SET coins=coins+? WHERE user_id=?",
                (total_pot, winner_id)
            )
        else:
            # Draw — split pot
            half = total_pot // 2
            ch = await (await db.execute(
                "SELECT challenger_id, challenged_id FROM fishing_challenges WHERE challenge_id=?",
                (challenge_id,)
            )).fetchone()
            if ch:
                await db.execute(
                    "UPDATE fishing_profile SET coins=coins+? WHERE user_id=?",
                    (half, ch[0])
                )
                await db.execute(
                    "UPDATE fishing_profile SET coins=coins+? WHERE user_id=?",
                    (total_pot - half, ch[1])
                )
        await db.execute(
            "UPDATE fishing_challenges SET status='completed' WHERE challenge_id=?",
            (challenge_id,)
        )
        await db.commit()


async def set_challenge_message_id(challenge_id: str, message_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_challenges SET message_id=? WHERE challenge_id=?",
            (message_id, challenge_id)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Tournaments
# ---------------------------------------------------------------------------

async def get_active_tournament(guild_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute("""
            SELECT * FROM fishing_tournaments
            WHERE guild_id=? AND status='active' AND ends_at>?
            ORDER BY started_at DESC LIMIT 1
        """, (guild_id, time.time()))).fetchone()
        return dict(row) if row else None


async def create_tournament(tournament_id: str, guild_id: str, channel_id: str,
                             started_by: str, duration_secs: int,
                             reward_coins: int) -> None:
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO fishing_tournaments
                (tournament_id, guild_id, channel_id, started_by,
                 started_at, ends_at, status, reward_coins)
            VALUES (?, ?, ?, ?, ?, ?, 'active', ?)
        """, (tournament_id, guild_id, channel_id, started_by,
              now, now + duration_secs, reward_coins))
        await db.commit()


async def add_tournament_score(tournament_id: str, user_id: str, points: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO fishing_tournament_scores (tournament_id, user_id, score)
            VALUES (?, ?, ?)
            ON CONFLICT(tournament_id, user_id) DO UPDATE SET score=score+?
        """, (tournament_id, user_id, points, points))
        await db.commit()


async def get_tournament_scores(tournament_id: str, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute("""
            SELECT * FROM fishing_tournament_scores
            WHERE tournament_id=? ORDER BY score DESC LIMIT ?
        """, (tournament_id, limit))).fetchall()
        return [dict(r) for r in rows]


async def end_tournament(tournament_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_tournaments SET status='ended' WHERE tournament_id=?",
            (tournament_id,)
        )
        await db.commit()


async def set_tournament_message_id(tournament_id: str, message_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_tournaments SET message_id=? WHERE tournament_id=?",
            (message_id, tournament_id)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Fish of the Day
# ---------------------------------------------------------------------------

async def get_or_set_daily_bonus_fish(date_str: str) -> str:
    """Return today's bonus fish ID, creating it if it doesn't exist yet."""
    from .constants import FISH
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT fish_id FROM fishing_daily_bonus WHERE date=?", (date_str,)
        )).fetchone()
        if row:
            return row[0]
        # Pick a non-common fish for Fish of the Day (rare or better feels rewarding)
        candidates = [fid for fid, fd in FISH.items()
                      if fd["tier"] in ("rare", "epic", "legendary")]
        chosen = random.choice(candidates)
        await db.execute(
            "INSERT OR IGNORE INTO fishing_daily_bonus (date, fish_id) VALUES (?, ?)",
            (date_str, chosen)
        )
        await db.commit()
        return chosen


# ---------------------------------------------------------------------------
# Crew Wars (weekly XP tracking)
# ---------------------------------------------------------------------------

async def add_crew_weekly_xp(crew_id: str, user_id: str,
                              xp: int, week_key: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO fishing_crew_weekly (crew_id, week_key, xp_gained)
            VALUES (?, ?, ?)
            ON CONFLICT(crew_id, week_key) DO UPDATE SET xp_gained=xp_gained+?
        """, (crew_id, week_key, xp, xp))
        await db.execute("""
            INSERT INTO fishing_crew_weekly_members
                (crew_id, user_id, week_key, xp_contributed)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(crew_id, user_id, week_key) DO UPDATE SET
                xp_contributed=xp_contributed+?
        """, (crew_id, user_id, week_key, xp, xp))
        await db.commit()


async def get_crew_weekly_leaderboard(week_key: str, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute("""
            SELECT cw.crew_id, cw.xp_gained, fc.name, fc.captain_id
            FROM fishing_crew_weekly cw
            JOIN fishing_crews fc ON cw.crew_id=fc.crew_id
            WHERE cw.week_key=?
            ORDER BY cw.xp_gained DESC LIMIT ?
        """, (week_key, limit))).fetchall()
        return [dict(r) for r in rows]


async def get_crew_weekly_top_member(crew_id: str, week_key: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute("""
            SELECT * FROM fishing_crew_weekly_members
            WHERE crew_id=? AND week_key=?
            ORDER BY xp_contributed DESC LIMIT 1
        """, (crew_id, week_key))).fetchone()
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# Weather (guild-scoped, lazy-init per /fish call)
# ---------------------------------------------------------------------------

async def get_weather(guild_id: str) -> dict | None:
    """Return the active weather row for a guild, or None if expired / missing."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_weather WHERE guild_id=? AND ends_at>?",
            (guild_id, time.time()),
        )).fetchone()
        return dict(row) if row else None


async def set_weather(guild_id: str, weather_id: str, duration_secs: int) -> dict:
    """Set (or replace) the weather for a guild. Returns the new row."""
    now  = time.time()
    ends = now + duration_secs
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO fishing_weather (guild_id, weather_id, started_at, ends_at)
            VALUES (?, ?, ?, ?)
        """, (guild_id, weather_id, now, ends))
        await db.commit()
    return {"guild_id": guild_id, "weather_id": weather_id, "started_at": now, "ends_at": ends}
