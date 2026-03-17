"""db.py — Fishing system database layer."""

import time
from pathlib import Path

import aiosqlite

DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "fishing.db"

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS fishing_profile (
    user_id        TEXT PRIMARY KEY,
    zone_id        TEXT    DEFAULT 'zone_novice_pond',
    total_xp       INTEGER DEFAULT 0,
    coins          INTEGER DEFAULT 0,
    total_catches  INTEGER DEFAULT 0,
    rare_catches   INTEGER DEFAULT 0,
    epic_catches   INTEGER DEFAULT 0,
    legendary_catches INTEGER DEFAULT 0,
    hot_streak     INTEGER DEFAULT 0,
    last_fished    REAL    DEFAULT 0,
    prestige       INTEGER DEFAULT 0,
    title          TEXT    DEFAULT NULL,
    nqsc_fishes    INTEGER DEFAULT 0,
    void_fishes    INTEGER DEFAULT 0,
    speed_window   TEXT    DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS fishing_equipment (
    user_id    TEXT PRIMARY KEY,
    rod        TEXT DEFAULT 'rod_driftwood',
    reel       TEXT DEFAULT 'reel_basic',
    line       TEXT DEFAULT 'line_thin',
    hook       TEXT DEFAULT 'hook_basic',
    tackle_box TEXT DEFAULT NULL,
    vest       TEXT DEFAULT NULL,
    boat       TEXT DEFAULT NULL,
    lure       TEXT DEFAULT NULL,
    bait       TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS fishing_inventory (
    user_id  TEXT NOT NULL,
    item_id  TEXT NOT NULL,
    quantity INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE IF NOT EXISTS fishing_codex (
    user_id      TEXT NOT NULL,
    fish_id      TEXT NOT NULL,
    total_caught INTEGER DEFAULT 1,
    best_weight  REAL    DEFAULT 0,
    first_caught REAL    DEFAULT 0,
    PRIMARY KEY (user_id, fish_id)
);

CREATE TABLE IF NOT EXISTS fishing_achievements (
    user_id   TEXT NOT NULL,
    badge_id  TEXT NOT NULL,
    earned_at REAL DEFAULT 0,
    PRIMARY KEY (user_id, badge_id)
);

CREATE TABLE IF NOT EXISTS fishing_buffs (
    user_id    TEXT PRIMARY KEY,
    buff_id    TEXT NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fishing_records (
    fish_id   TEXT PRIMARY KEY,
    user_id   TEXT NOT NULL,
    weight    REAL NOT NULL,
    caught_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fishing_expeditions (
    user_id     TEXT PRIMARY KEY,
    route_id    TEXT NOT NULL,
    duration_key TEXT NOT NULL,
    started_at  REAL NOT NULL,
    ends_at     REAL NOT NULL,
    collected   INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fishing_bosses (
    boss_fight_id TEXT PRIMARY KEY,
    boss_id       TEXT NOT NULL,
    zone_id       TEXT NOT NULL,
    spawned_at    REAL NOT NULL,
    expires_at    REAL NOT NULL,
    hp_max        INTEGER NOT NULL,
    hp_current    INTEGER NOT NULL,
    status        TEXT DEFAULT 'active',
    guild_id      TEXT NOT NULL,
    channel_id    TEXT NOT NULL,
    message_id    TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS fishing_boss_participants (
    boss_fight_id TEXT NOT NULL,
    user_id       TEXT NOT NULL,
    damage_dealt  INTEGER DEFAULT 0,
    PRIMARY KEY (boss_fight_id, user_id)
);

CREATE TABLE IF NOT EXISTS fishing_crews (
    crew_id    TEXT PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    captain_id TEXT NOT NULL,
    crew_xp    INTEGER DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fishing_crew_members (
    crew_id        TEXT NOT NULL,
    user_id        TEXT PRIMARY KEY,
    joined_at      REAL NOT NULL,
    contribution_xp INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fishing_daily_quests (
    user_id    TEXT NOT NULL,
    quest_date TEXT NOT NULL,
    quest_id   TEXT NOT NULL,
    progress   INTEGER DEFAULT 0,
    completed  INTEGER DEFAULT 0,
    claimed    INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, quest_date, quest_id)
);

CREATE TABLE IF NOT EXISTS fishing_quest_streak (
    user_id        TEXT PRIMARY KEY,
    current_streak INTEGER DEFAULT 0,
    last_claim_date TEXT DEFAULT NULL,
    total_claimed  INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fishing_enchantments (
    user_id    TEXT NOT NULL,
    slot       TEXT NOT NULL,
    bonus_type TEXT NOT NULL,
    bonus_value REAL NOT NULL,
    level      INTEGER NOT NULL,
    PRIMARY KEY (user_id, slot)
);

CREATE TABLE IF NOT EXISTS fishing_challenges (
    challenge_id  TEXT PRIMARY KEY,
    challenger_id TEXT NOT NULL,
    challenged_id TEXT NOT NULL,
    stakes        INTEGER NOT NULL,
    status        TEXT DEFAULT 'pending',
    created_at    REAL NOT NULL,
    expires_at    REAL NOT NULL,
    channel_id    TEXT NOT NULL,
    message_id    TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS fishing_challenge_casts (
    challenge_id TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    cast_num     INTEGER NOT NULL,
    fish_id      TEXT DEFAULT NULL,
    weight       REAL DEFAULT 0,
    escaped      INTEGER DEFAULT 0,
    PRIMARY KEY (challenge_id, user_id, cast_num)
);

CREATE TABLE IF NOT EXISTS fishing_tournaments (
    tournament_id TEXT PRIMARY KEY,
    guild_id      TEXT NOT NULL,
    channel_id    TEXT NOT NULL,
    started_by    TEXT NOT NULL,
    started_at    REAL NOT NULL,
    ends_at       REAL NOT NULL,
    status        TEXT DEFAULT 'active',
    reward_coins  INTEGER DEFAULT 0,
    message_id    TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS fishing_tournament_scores (
    tournament_id TEXT NOT NULL,
    user_id       TEXT NOT NULL,
    score         INTEGER DEFAULT 0,
    PRIMARY KEY (tournament_id, user_id)
);

CREATE TABLE IF NOT EXISTS fishing_daily_bonus (
    date    TEXT PRIMARY KEY,
    fish_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fishing_crew_weekly (
    crew_id  TEXT NOT NULL,
    week_key TEXT NOT NULL,
    xp_gained INTEGER DEFAULT 0,
    PRIMARY KEY (crew_id, week_key)
);

CREATE TABLE IF NOT EXISTS fishing_crew_weekly_members (
    crew_id   TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    week_key  TEXT NOT NULL,
    xp_contributed INTEGER DEFAULT 0,
    PRIMARY KEY (crew_id, user_id, week_key)
);

CREATE TABLE IF NOT EXISTS fishing_durability (
    user_id     TEXT NOT NULL,
    item_id     TEXT NOT NULL,
    current_dur INTEGER NOT NULL,
    max_dur     INTEGER NOT NULL,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE IF NOT EXISTS fishing_history (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id   TEXT NOT NULL,
    fish_id   TEXT NOT NULL,
    tier      TEXT NOT NULL,
    weight    REAL NOT NULL,
    xp        INTEGER NOT NULL,
    coins     INTEGER NOT NULL,
    escaped   INTEGER NOT NULL DEFAULT 0,
    zone_id   TEXT NOT NULL,
    caught_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fishing_weather (
    guild_id   TEXT PRIMARY KEY,
    weather_id TEXT NOT NULL,
    started_at REAL NOT NULL,
    ends_at    REAL NOT NULL
);
"""


async def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.executescript(SCHEMA)
        await db.commit()


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

async def get_profile(user_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_profile WHERE user_id=?", (user_id,)
        )).fetchone()
        return dict(row) if row else None


async def ensure_profile(user_id: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("INSERT OR IGNORE INTO fishing_profile (user_id) VALUES (?)", (user_id,))
        await db.execute("INSERT OR IGNORE INTO fishing_equipment (user_id) VALUES (?)", (user_id,))
        await db.commit()
        row = await (await db.execute(
            "SELECT * FROM fishing_profile WHERE user_id=?", (user_id,)
        )).fetchone()
        return dict(row)


async def set_zone(user_id: str, zone_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_profile SET zone_id=? WHERE user_id=?", (zone_id, user_id)
        )
        await db.commit()


async def set_title(user_id: str, title: str | None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_profile SET title=? WHERE user_id=?", (title, user_id)
        )
        await db.commit()


async def do_prestige(user_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE fishing_profile SET
                total_xp=0, prestige=prestige+1, zone_id='zone_novice_pond', coins=0
            WHERE user_id=?
        """, (user_id,))
        # Reset gear to starter (keep boat, tackle, vest — quality of life)
        await db.execute("""
            UPDATE fishing_equipment SET
                rod='rod_driftwood', reel='reel_basic', line='line_thin', hook='hook_basic',
                lure=NULL, bait=NULL
            WHERE user_id=?
        """, (user_id,))
        # Clear consumables, enchants, and stale durability rows
        await db.execute("DELETE FROM fishing_inventory    WHERE user_id=?", (user_id,))
        await db.execute("DELETE FROM fishing_enchantments WHERE user_id=?", (user_id,))
        await db.execute("DELETE FROM fishing_durability   WHERE user_id=?", (user_id,))
        await db.commit()


# ---------------------------------------------------------------------------
# Equipment
# ---------------------------------------------------------------------------

async def get_equipment(user_id: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_equipment WHERE user_id=?", (user_id,)
        )).fetchone()
        if not row:
            await db.execute("INSERT OR IGNORE INTO fishing_equipment (user_id) VALUES (?)", (user_id,))
            await db.commit()
            row = await (await db.execute(
                "SELECT * FROM fishing_equipment WHERE user_id=?", (user_id,)
            )).fetchone()
        return dict(row)


async def set_equipment_slot(user_id: str, slot: str, item_id: str | None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE fishing_equipment SET {slot}=? WHERE user_id=?", (item_id, user_id)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------

async def get_inventory(user_id: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_inventory WHERE user_id=? AND quantity>0 ORDER BY item_id",
            (user_id,)
        )).fetchall()
        return [dict(r) for r in rows]


async def get_item_count(user_id: str, item_id: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT quantity FROM fishing_inventory WHERE user_id=? AND item_id=?",
            (user_id, item_id)
        )).fetchone()
        return row[0] if row else 0


async def add_item(user_id: str, item_id: str, qty: int = 1) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO fishing_inventory (user_id, item_id, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, item_id) DO UPDATE SET quantity=quantity+?
        """, (user_id, item_id, qty, qty))
        await db.commit()


async def remove_item(user_id: str, item_id: str, qty: int = 1) -> bool:
    """Returns True if removed successfully, False if insufficient quantity."""
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT quantity FROM fishing_inventory WHERE user_id=? AND item_id=?",
            (user_id, item_id)
        )).fetchone()
        if not row or row[0] < qty:
            return False
        await db.execute(
            "UPDATE fishing_inventory SET quantity=quantity-? WHERE user_id=? AND item_id=?",
            (qty, user_id, item_id)
        )
        await db.commit()
        return True


async def spend_coins(user_id: str, amount: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT coins FROM fishing_profile WHERE user_id=?", (user_id,)
        )).fetchone()
        if not row or row[0] < amount:
            return False
        await db.execute(
            "UPDATE fishing_profile SET coins=coins-? WHERE user_id=?", (amount, user_id)
        )
        await db.commit()
        return True


# ---------------------------------------------------------------------------
# Catch update  (called after every cast)
# ---------------------------------------------------------------------------

async def update_after_catch(user_id: str, xp: int, coins: int,
                              fish_id: str, weight: float,
                              escaped: bool, zone_id: str,
                              escape_penalty: int = 0) -> dict:
    """Update profile + codex. Returns updated profile dict."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        now = time.time()

        from .constants import FISH
        tier = FISH[fish_id]["tier"] if fish_id in FISH else "common"

        tier_col = {"rare": "rare_catches", "epic": "epic_catches",
                    "legendary": "legendary_catches"}.get(tier, None)

        nqsc_inc = 1 if zone_id == "zone_nqsc_reservoir" and not escaped else 0
        void_inc = 1 if zone_id == "zone_void_rift" and not escaped else 0

        if not escaped:
            if tier_col:
                await db.execute(f"""
                    UPDATE fishing_profile SET
                        total_xp=total_xp+?, coins=coins+?,
                        total_catches=total_catches+1, {tier_col}={tier_col}+1,
                        hot_streak=hot_streak+1, last_fished=?,
                        nqsc_fishes=nqsc_fishes+?, void_fishes=void_fishes+?
                    WHERE user_id=?
                """, (xp, coins, now, nqsc_inc, void_inc, user_id))
            else:
                await db.execute("""
                    UPDATE fishing_profile SET
                        total_xp=total_xp+?, coins=coins+?,
                        total_catches=total_catches+1,
                        hot_streak=hot_streak+1, last_fished=?,
                        nqsc_fishes=nqsc_fishes+?, void_fishes=void_fishes+?
                    WHERE user_id=?
                """, (xp, coins, now, nqsc_inc, void_inc, user_id))

            await db.execute("""
                INSERT INTO fishing_codex (user_id, fish_id, total_caught, best_weight, first_caught)
                VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(user_id, fish_id) DO UPDATE SET
                    total_caught=total_caught+1,
                    best_weight=MAX(best_weight, ?)
            """, (user_id, fish_id, weight, now, weight))
        else:
            await db.execute(
                """UPDATE fishing_profile SET
                    hot_streak=0, last_fished=?,
                    coins=MAX(0, coins-?)
                WHERE user_id=?""",
                (now, escape_penalty, user_id)
            )

        await db.commit()
        row = await (await db.execute(
            "SELECT * FROM fishing_profile WHERE user_id=?", (user_id,)
        )).fetchone()
        return dict(row)


# ---------------------------------------------------------------------------
# Codex
# ---------------------------------------------------------------------------

async def get_codex(user_id: str) -> dict[str, dict]:
    """Return {fish_id: row_dict} for all discovered fish."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_codex WHERE user_id=?", (user_id,)
        )).fetchall()
        return {r["fish_id"]: dict(r) for r in rows}


async def get_codex_entry(user_id: str, fish_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_codex WHERE user_id=? AND fish_id=?", (user_id, fish_id)
        )).fetchone()
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# Achievements
# ---------------------------------------------------------------------------

async def get_achievements(user_id: str) -> set[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        rows = await (await db.execute(
            "SELECT badge_id FROM fishing_achievements WHERE user_id=?", (user_id,)
        )).fetchall()
        return {r[0] for r in rows}


async def grant_achievement(user_id: str, badge_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR IGNORE INTO fishing_achievements (user_id, badge_id, earned_at)
            VALUES (?, ?, ?)
        """, (user_id, badge_id, time.time()))
        await db.commit()


async def grant_codex_reward(user_id: str, coins: int, xp: int) -> None:
    """Credit bonus coins and XP for completing a codex tier."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_profile SET coins=coins+?, total_xp=total_xp+? WHERE user_id=?",
            (coins, xp, user_id)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Buffs
# ---------------------------------------------------------------------------

async def get_active_buff(user_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_buffs WHERE user_id=? AND expires_at>?",
            (user_id, time.time())
        )).fetchone()
        return dict(row) if row else None


async def apply_buff(user_id: str, buff_id: str, duration: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO fishing_buffs (user_id, buff_id, expires_at)
            VALUES (?, ?, ?)
        """, (user_id, buff_id, time.time() + duration))
        await db.commit()


# ---------------------------------------------------------------------------
# Rod Durability
# ---------------------------------------------------------------------------

async def get_rod_durability(user_id: str, rod_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_durability WHERE user_id=? AND item_id=?",
            (user_id, rod_id),
        )).fetchone()
        return dict(row) if row else None


async def ensure_rod_durability(user_id: str, rod_id: str, max_dur: int) -> dict:
    """Return existing durability row, creating it at full health if missing."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_durability WHERE user_id=? AND item_id=?",
            (user_id, rod_id),
        )).fetchone()
        if row:
            return dict(row)
        await db.execute(
            "INSERT INTO fishing_durability (user_id, item_id, current_dur, max_dur) VALUES (?,?,?,?)",
            (user_id, rod_id, max_dur, max_dur),
        )
        await db.commit()
        return {"user_id": user_id, "item_id": rod_id, "current_dur": max_dur, "max_dur": max_dur}


async def drain_rod_durability(user_id: str, rod_id: str, amount: int) -> int:
    """Reduce durability by amount (floor 0). Returns new current_dur."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_durability SET current_dur=MAX(0, current_dur-?) WHERE user_id=? AND item_id=?",
            (amount, user_id, rod_id),
        )
        await db.commit()
        row = await (await db.execute(
            "SELECT current_dur FROM fishing_durability WHERE user_id=? AND item_id=?",
            (user_id, rod_id),
        )).fetchone()
        return row[0] if row else 0


async def repair_rod(user_id: str, rod_id: str, cost: int) -> bool:
    """Deduct coins and restore rod to max durability. Returns False if can't afford."""
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT coins FROM fishing_profile WHERE user_id=?", (user_id,)
        )).fetchone()
        if not row or row[0] < cost:
            return False
        await db.execute(
            "UPDATE fishing_profile SET coins=coins-? WHERE user_id=?", (cost, user_id)
        )
        await db.execute(
            "UPDATE fishing_durability SET current_dur=max_dur WHERE user_id=? AND item_id=?",
            (user_id, rod_id),
        )
        await db.commit()
        return True


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------

async def check_and_update_record(user_id: str, fish_id: str, weight: float) -> bool:
    """Returns True if a new server record was set."""
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT weight FROM fishing_records WHERE fish_id=?", (fish_id,)
        )).fetchone()
        if row and row[0] >= weight:
            return False
        await db.execute("""
            INSERT OR REPLACE INTO fishing_records (fish_id, user_id, weight, caught_at)
            VALUES (?, ?, ?, ?)
        """, (fish_id, user_id, weight, time.time()))
        await db.commit()
        return True


async def get_all_records() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_records ORDER BY fish_id"
        )).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Leaderboard
# ---------------------------------------------------------------------------

async def get_leaderboard(column: str = "total_xp", limit: int = 10) -> list[dict]:
    allowed = {"total_xp", "total_catches", "prestige", "coins"}
    if column not in allowed:
        column = "total_xp"
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if column == "total_xp":
            # Sort by effective XP: prestige resets total_xp to 0, so we weight
            # each prestige level as one full max-level playthrough.
            from .constants import XP_TABLE, MAX_LEVEL
            max_xp = XP_TABLE[MAX_LEVEL]
            rows = await (await db.execute(
                "SELECT * FROM fishing_profile ORDER BY (prestige * ? + total_xp) DESC LIMIT ?",
                (max_xp, limit),
            )).fetchall()
        else:
            rows = await (await db.execute(
                f"SELECT * FROM fishing_profile ORDER BY {column} DESC LIMIT ?", (limit,)
            )).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Expeditions
# ---------------------------------------------------------------------------

async def get_expedition(user_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_expeditions WHERE user_id=?", (user_id,)
        )).fetchone()
        return dict(row) if row else None


async def start_expedition(user_id: str, route_id: str, duration_key: str, duration_secs: int) -> None:
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO fishing_expeditions
                (user_id, route_id, duration_key, started_at, ends_at, collected)
            VALUES (?, ?, ?, ?, ?, 0)
        """, (user_id, route_id, duration_key, now, now + duration_secs))
        await db.commit()


async def collect_expedition(user_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_expeditions SET collected=1 WHERE user_id=?", (user_id,)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Boss Fights
# ---------------------------------------------------------------------------

async def create_boss_fight(fight_id: str, boss_id: str, zone_id: str,
                             hp: int, timeout: int,
                             guild_id: str, channel_id: str) -> None:
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR IGNORE INTO fishing_bosses
                (boss_fight_id, boss_id, zone_id, spawned_at, expires_at,
                 hp_max, hp_current, status, guild_id, channel_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
        """, (fight_id, boss_id, zone_id, now, now + timeout, hp, hp, guild_id, channel_id))
        await db.commit()


async def get_boss_fight(fight_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_bosses WHERE boss_fight_id=?", (fight_id,)
        )).fetchone()
        return dict(row) if row else None


async def get_active_boss_in_zone(zone_id: str, guild_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute("""
            SELECT * FROM fishing_bosses
            WHERE zone_id=? AND guild_id=? AND status='active' AND expires_at>?
            ORDER BY spawned_at DESC LIMIT 1
        """, (zone_id, guild_id, time.time()))).fetchone()
        return dict(row) if row else None


async def deal_boss_damage(fight_id: str, user_id: str, damage: int) -> dict | None:
    """Apply damage, record participant. Returns updated boss row or None if already dead."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_bosses WHERE boss_fight_id=? AND status='active'", (fight_id,)
        )).fetchone()
        if not row:
            return None
        new_hp = max(0, row["hp_current"] - damage)
        new_status = "defeated" if new_hp == 0 else "active"
        await db.execute(
            "UPDATE fishing_bosses SET hp_current=?, status=? WHERE boss_fight_id=?",
            (new_hp, new_status, fight_id)
        )
        await db.execute("""
            INSERT INTO fishing_boss_participants (boss_fight_id, user_id, damage_dealt)
            VALUES (?, ?, ?)
            ON CONFLICT(boss_fight_id, user_id) DO UPDATE SET damage_dealt=damage_dealt+?
        """, (fight_id, user_id, damage, damage))
        await db.commit()
        updated = await (await db.execute(
            "SELECT * FROM fishing_bosses WHERE boss_fight_id=?", (fight_id,)
        )).fetchone()
        return dict(updated)


async def get_boss_participants(fight_id: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_boss_participants WHERE boss_fight_id=? ORDER BY damage_dealt DESC",
            (fight_id,)
        )).fetchall()
        return [dict(r) for r in rows]


async def set_boss_message_id(fight_id: str, message_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_bosses SET message_id=? WHERE boss_fight_id=?", (message_id, fight_id)
        )
        await db.commit()


async def expire_old_bosses() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_bosses SET status='expired' WHERE status='active' AND expires_at<?",
            (time.time(),)
        )
        await db.commit()


async def get_all_active_bosses() -> list[dict]:
    """Return all currently active boss fights (used to re-register persistent views on startup)."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_bosses WHERE status='active' AND expires_at>?",
            (time.time(),)
        )).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Crews
# ---------------------------------------------------------------------------

async def create_crew(crew_id: str, name: str, captain_id: str) -> bool:
    """Returns False if name already taken."""
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT INTO fishing_crews (crew_id, name, captain_id, crew_xp, created_at) VALUES (?,?,?,0,?)",
                (crew_id, name, captain_id, time.time())
            )
            await db.execute(
                "INSERT INTO fishing_crew_members (crew_id, user_id, joined_at, contribution_xp) VALUES (?,?,?,0)",
                (crew_id, captain_id, time.time())
            )
            await db.commit()
        return True
    except aiosqlite.IntegrityError:
        return False


async def get_crew_by_member(user_id: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute("""
            SELECT c.* FROM fishing_crews c
            JOIN fishing_crew_members m ON c.crew_id=m.crew_id
            WHERE m.user_id=?
        """, (user_id,))).fetchone()
        return dict(row) if row else None


async def get_crew_by_name(name: str) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_crews WHERE LOWER(name)=LOWER(?)", (name,)
        )).fetchone()
        return dict(row) if row else None


async def get_crew_members(crew_id: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_crew_members WHERE crew_id=? ORDER BY contribution_xp DESC",
            (crew_id,)
        )).fetchall()
        return [dict(r) for r in rows]


async def get_crew_member_count(crew_id: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT COUNT(*) FROM fishing_crew_members WHERE crew_id=?", (crew_id,)
        )).fetchone()
        return row[0] if row else 0


async def join_crew(crew_id: str, user_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO fishing_crew_members (crew_id, user_id, joined_at) VALUES (?,?,?)",
            (crew_id, user_id, time.time())
        )
        await db.commit()


async def leave_crew(user_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM fishing_crew_members WHERE user_id=?", (user_id,)
        )
        await db.commit()


async def add_crew_xp(crew_id: str, user_id: str, xp: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE fishing_crews SET crew_xp=crew_xp+? WHERE crew_id=?", (xp, crew_id)
        )
        await db.execute("""
            UPDATE fishing_crew_members SET contribution_xp=contribution_xp+?
            WHERE crew_id=? AND user_id=?
        """, (xp, crew_id, user_id))
        await db.commit()


async def disband_crew(crew_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM fishing_crew_members WHERE crew_id=?", (crew_id,))
        await db.execute("DELETE FROM fishing_crews WHERE crew_id=?", (crew_id,))
        await db.commit()


async def get_crew_leaderboard(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_crews ORDER BY crew_xp DESC LIMIT ?", (limit,)
        )).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Daily Quests
# ---------------------------------------------------------------------------

async def get_daily_quests(user_id: str, quest_date: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT * FROM fishing_daily_quests WHERE user_id=? AND quest_date=?",
            (user_id, quest_date)
        )).fetchall()
        return [dict(r) for r in rows]


async def assign_daily_quests(user_id: str, quest_date: str, quest_ids: list[str]) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        for qid in quest_ids:
            await db.execute("""
                INSERT OR IGNORE INTO fishing_daily_quests
                    (user_id, quest_date, quest_id, progress, completed, claimed)
                VALUES (?, ?, ?, 0, 0, 0)
            """, (user_id, quest_date, qid))
        await db.commit()


async def update_quest_progress(user_id: str, quest_date: str, quest_id: str, amount: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE fishing_daily_quests
            SET progress=progress+?
            WHERE user_id=? AND quest_date=? AND quest_id=? AND completed=0
        """, (amount, user_id, quest_date, quest_id))
        await db.commit()


async def mark_quest_complete(user_id: str, quest_date: str, quest_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE fishing_daily_quests SET completed=1
            WHERE user_id=? AND quest_date=? AND quest_id=?
        """, (user_id, quest_date, quest_id))
        await db.commit()


async def claim_quest_reward(user_id: str, quest_date: str, quest_id: str) -> bool:
    """Mark claimed. Returns False if already claimed or not complete."""
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (await db.execute(
            "SELECT completed, claimed FROM fishing_daily_quests WHERE user_id=? AND quest_date=? AND quest_id=?",
            (user_id, quest_date, quest_id)
        )).fetchone()
        if not row or not row[0] or row[1]:
            return False
        await db.execute("""
            UPDATE fishing_daily_quests SET claimed=1
            WHERE user_id=? AND quest_date=? AND quest_id=?
        """, (user_id, quest_date, quest_id))
        await db.commit()
        return True


async def get_quest_streak(user_id: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_quest_streak WHERE user_id=?", (user_id,)
        )).fetchone()
        if row:
            return dict(row)
        return {"user_id": user_id, "current_streak": 0, "last_claim_date": None, "total_claimed": 0}


async def update_quest_streak(user_id: str, today: str) -> int:
    """Update streak for today. Returns new streak value."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        row = await (await db.execute(
            "SELECT * FROM fishing_quest_streak WHERE user_id=?", (user_id,)
        )).fetchone()
        from datetime import datetime, timedelta
        today_dt = datetime.strptime(today, "%Y-%m-%d")
        if row:
            last = row["last_claim_date"]
            streak = row["current_streak"]
            total  = row["total_claimed"]
            if last:
                last_dt = datetime.strptime(last, "%Y-%m-%d")
                streak = streak + 1 if (today_dt - last_dt).days == 1 else 1
            else:
                streak = 1
            total += 1
            await db.execute("""
                UPDATE fishing_quest_streak
                SET current_streak=?, last_claim_date=?, total_claimed=?
                WHERE user_id=?
            """, (streak, today, total, user_id))
        else:
            streak = 1
            await db.execute("""
                INSERT INTO fishing_quest_streak (user_id, current_streak, last_claim_date, total_claimed)
                VALUES (?, 1, ?, 1)
            """, (user_id, today))
        await db.commit()
        return streak


# ---------------------------------------------------------------------------
# Catch history
# ---------------------------------------------------------------------------

async def add_history_entry(
    user_id: str, fish_id: str, tier: str, weight: float,
    xp: int, coins: int, escaped: bool, zone_id: str,
) -> None:
    """Insert a catch into the rolling history, keeping at most 20 rows per user."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO fishing_history
                (user_id, fish_id, tier, weight, xp, coins, escaped, zone_id, caught_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, fish_id, tier, weight, xp, coins, int(escaped), zone_id, time.time()))
        # Prune to 20 most recent
        await db.execute("""
            DELETE FROM fishing_history
            WHERE user_id=? AND id NOT IN (
                SELECT id FROM fishing_history WHERE user_id=? ORDER BY caught_at DESC LIMIT 20
            )
        """, (user_id, user_id))
        await db.commit()


async def get_history(user_id: str, limit: int = 15) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute("""
            SELECT * FROM fishing_history WHERE user_id=? ORDER BY caught_at DESC LIMIT ?
        """, (user_id, limit))).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Data Wipe (admin only)
# ---------------------------------------------------------------------------

# All tables that should be fully cleared on a wipe.
_WIPE_TABLES = [
    "fishing_profile", "fishing_equipment", "fishing_inventory",
    "fishing_codex", "fishing_achievements", "fishing_buffs",
    "fishing_records", "fishing_expeditions", "fishing_bosses",
    "fishing_boss_participants", "fishing_crews", "fishing_crew_members",
    "fishing_daily_quests", "fishing_quest_streak", "fishing_enchantments",
    "fishing_challenges", "fishing_challenge_casts", "fishing_tournaments",
    "fishing_tournament_scores", "fishing_daily_bonus", "fishing_crew_weekly",
    "fishing_crew_weekly_members", "fishing_durability", "fishing_history",
    "fishing_weather",
]

async def snapshot_prestiges() -> list[dict]:
    """Return [{user_id, prestige}] for all users with prestige >= 1."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute(
            "SELECT user_id, prestige FROM fishing_profile WHERE prestige >= 1"
        )).fetchall()
        return [dict(r) for r in rows]

async def wipe_all_data() -> int:
    """Delete every row from all fishing tables. Returns number of users wiped."""
    async with aiosqlite.connect(DB_PATH) as db:
        count = (await (await db.execute(
            "SELECT COUNT(*) FROM fishing_profile"
        )).fetchone())[0]
        for table in _WIPE_TABLES:
            await db.execute(f"DELETE FROM {table}")
        await db.commit()
        return count

async def grant_compensation_title(user_id: str, badge_id: str) -> None:
    """Re-insert a single achievement row (used after wipe to restore comp titles)."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR IGNORE INTO fishing_achievements (user_id, badge_id, earned_at)
            VALUES (?, ?, ?)
        """, (user_id, badge_id, time.time()))
        await db.commit()
