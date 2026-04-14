# cogs/community/reddit_mirror/db.py
"""SQLite database layer for Reddit ↔ Discord ID mapping."""

import logging
import time

from core.database import DatabaseManager

from .config import DB_PATH

logger = logging.getLogger(__name__)

SCHEMA = """\
CREATE TABLE IF NOT EXISTS posts (
    reddit_id          TEXT PRIMARY KEY,
    discord_thread_id  INTEGER NOT NULL,
    discord_message_id INTEGER NOT NULL,
    author             TEXT,
    created_at         REAL
);

CREATE TABLE IF NOT EXISTS comments (
    reddit_id          TEXT PRIMARY KEY,
    post_reddit_id     TEXT NOT NULL,
    discord_message_id INTEGER NOT NULL,
    author             TEXT,
    FOREIGN KEY (post_reddit_id) REFERENCES posts(reddit_id)
);

CREATE TABLE IF NOT EXISTS modmail (
    conversation_id    TEXT PRIMARY KEY,
    discord_thread_id  INTEGER NOT NULL,
    subject            TEXT,
    last_message_id    TEXT
);

CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


class MirrorDB:
    """Thin wrapper around DatabaseManager for mirror-specific queries."""

    def __init__(self):
        self._db = DatabaseManager(DB_PATH)

    async def connect(self):
        await self._db.connect()
        # Create tables (executescript handles multiple statements)
        await self._db.executescript(SCHEMA)

    async def close(self):
        await self._db.close()

    # ── State ────────────────────────────────────────────────────────────────

    async def get_state(self, key: str) -> str | None:
        row = await self._db.fetchrow("SELECT value FROM state WHERE key = ?", (key,))
        return row["value"] if row else None

    async def set_state(self, key: str, value: str):
        await self._db.execute(
            "INSERT INTO state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # ── Posts ────────────────────────────────────────────────────────────────

    async def has_post(self, reddit_id: str) -> bool:
        row = await self._db.fetchrow("SELECT 1 FROM posts WHERE reddit_id = ?", (reddit_id,))
        return row is not None

    async def add_post(self, reddit_id: str, thread_id: int, message_id: int,
                       author: str, created_at: float):
        await self._db.execute(
            "INSERT OR IGNORE INTO posts (reddit_id, discord_thread_id, discord_message_id, author, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (reddit_id, thread_id, message_id, author, created_at),
        )

    async def get_recent_posts(self, since: float) -> list:
        """Return posts created after `since` (unix timestamp)."""
        return await self._db.fetchall(
            "SELECT * FROM posts WHERE created_at >= ? ORDER BY created_at DESC",
            (since,),
        )

    async def get_post(self, reddit_id: str):
        return await self._db.fetchrow("SELECT * FROM posts WHERE reddit_id = ?", (reddit_id,))

    # ── Comments ─────────────────────────────────────────────────────────────

    async def has_comment(self, reddit_id: str) -> bool:
        row = await self._db.fetchrow("SELECT 1 FROM comments WHERE reddit_id = ?", (reddit_id,))
        return row is not None

    async def add_comment(self, reddit_id: str, post_reddit_id: str,
                          message_id: int, author: str):
        await self._db.execute(
            "INSERT OR IGNORE INTO comments (reddit_id, post_reddit_id, discord_message_id, author) "
            "VALUES (?, ?, ?, ?)",
            (reddit_id, post_reddit_id, message_id, author),
        )

    # ── Modmail ──────────────────────────────────────────────────────────────

    async def get_modmail(self, conversation_id: str):
        return await self._db.fetchrow(
            "SELECT * FROM modmail WHERE conversation_id = ?", (conversation_id,),
        )

    async def upsert_modmail(self, conversation_id: str, thread_id: int,
                             subject: str, last_message_id: str):
        await self._db.execute(
            "INSERT INTO modmail (conversation_id, discord_thread_id, subject, last_message_id) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(conversation_id) DO UPDATE SET last_message_id = excluded.last_message_id",
            (conversation_id, thread_id, subject, last_message_id),
        )
