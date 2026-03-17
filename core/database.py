import aiosqlite
import logging
from typing import Optional, List, Any, Dict, Tuple

logger = logging.getLogger(__name__)

class DatabaseManager:
    """
    A unified async database manager using aiosqlite.
    Enforces WAL mode and provides context management.
    """
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._pool: Optional[aiosqlite.Connection] = None

    async def connect(self):
        """Initializes the connection and enables WAL mode."""
        if self._pool is None:
            self._pool = await aiosqlite.connect(self.db_path)
            # Enable Write-Ahead Logging for concurrency
            await self._pool.execute("PRAGMA journal_mode=WAL;")
            # Enable foreign keys just in case
            await self._pool.execute("PRAGMA foreign_keys=ON;")
            await self._pool.commit()
            logger.info(f"Connected to database: {self.db_path} (WAL enabled)")

    async def close(self):
        """Closes the connection pool."""
        if self._pool:
            await self._pool.close()
            self._pool = None
            logger.info(f"Closed database connection: {self.db_path}")

    async def execute(self, query: str, params: Tuple = ()) -> int:
        """Executes a modification query (INSERT, UPDATE, DELETE) and returns the last row id."""
        if not self._pool:
            await self.connect()
        
        async with self._pool.execute(query, params) as cursor:
            await self._pool.commit()
            return cursor.lastrowid

    async def fetchrow(self, query: str, params: Tuple = ()) -> Optional[aiosqlite.Row]:
        """Fetches a single row."""
        if not self._pool:
            await self.connect()
            
        self._pool.row_factory = aiosqlite.Row
        async with self._pool.execute(query, params) as cursor:
            return await cursor.fetchone()

    async def fetchall(self, query: str, params: Tuple = ()) -> List[aiosqlite.Row]:
        """Fetches all rows."""
        if not self._pool:
            await self.connect()
            
        self._pool.row_factory = aiosqlite.Row
        async with self._pool.execute(query, params) as cursor:
            return await cursor.fetchall()

    async def executescript(self, script: str):
        """Executes a SQL script."""
        if not self._pool:
            await self.connect()
        
        await self._pool.executescript(script)
        await self._pool.commit()

# --- Pre-defined instances if needed, but classes should probably instantiate their own ---
# tickets_db = DatabaseManager('tickets.db')
# logs_db = DatabaseManager('moderation_logs.db')
