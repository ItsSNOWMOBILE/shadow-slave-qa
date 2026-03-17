# cogs/game/db/db.py
from __future__ import annotations

import os
from pathlib import Path
import aiosqlite
from contextlib import asynccontextmanager

DB_PATH = Path(os.getenv("SHADOW_DB_PATH", "data/shadow_slave.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS users (
  user_id TEXT PRIMARY KEY,
  rank TEXT NOT NULL DEFAULT 'Sleeper',
  location TEXT NOT NULL DEFAULT 'NQSC',
  shards INTEGER NOT NULL DEFAULT 0,
  core_progress INTEGER NOT NULL DEFAULT 0,
  true_name TEXT,
  divine_aspect INTEGER NOT NULL DEFAULT 0,
  aspect_name TEXT,
  stats_json TEXT,
  last_contract_ts INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS aspects (
  user_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  ability_name TEXT NOT NULL,
  innate_name TEXT NOT NULL,
  attribute_name TEXT NOT NULL,
  flaw_name TEXT NOT NULL,
  params_json TEXT,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS memories (
  item_id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  rank TEXT NOT NULL,
  slot TEXT NOT NULL,
  stats_json TEXT,
  effect_json TEXT,
  price INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS inventory (
  user_id TEXT NOT NULL,
  item_id INTEGER NOT NULL,
  equipped_slot TEXT,
  qty INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (user_id, item_id),
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (item_id) REFERENCES memories(item_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS echo_defs (
  echo_id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  rank TEXT NOT NULL,
  class TEXT NOT NULL,
  stats_json TEXT,
  behavior_json TEXT
);

CREATE TABLE IF NOT EXISTS echoes (
  user_id TEXT NOT NULL,
  echo_id INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, echo_id),
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (echo_id) REFERENCES echo_defs(echo_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ladder (
  user_id TEXT PRIMARY KEY,
  elo INTEGER NOT NULL DEFAULT 1000,
  wins INTEGER NOT NULL DEFAULT 0,
  losses INTEGER NOT NULL DEFAULT 0,
  last_play_ts INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);
"""

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA_SQL)
        await db.commit()

@asynccontextmanager
async def get_db():
    """
    Canonical DB accessor. Usage:

        async with get_db() as db:
            await db.execute(...)
            await db.commit()

    Notes:
    - DO NOT: `await get_db()`
    - Rows are dict-like: r["col"]
    - Foreign keys enforced per-connection
    """
    db = await aiosqlite.connect(DB_PATH, timeout=30)
    try:
        db.row_factory = aiosqlite.Row
        # must be set per-connection
        await db.execute("PRAGMA foreign_keys=ON;")
        await db.execute("PRAGMA journal_mode=WAL;")
        yield db
    finally:
        await db.close()
