"""
Unit tests for cogs/makicoins.py

Tests the core economy logic against a real in-memory SQLite database so no
temp files are created and tests are fully isolated.

Functions under test:
  - get_balance / update_balance
  - apply_interest
  - update_daily_streak  (cooldown gate, streak increment, streak reset,
                          reward scaling, cap at streak 5)

aiosqlite is NOT mocked — real SQL executes against `:memory:`.
commands.Cog gets a real stub class (Python 3.13 requirement).
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── Discord stubs ─────────────────────────────────────────────────────────────

class _CogBase:
    """Real stub for commands.Cog — avoids MagicMock MRO breakage in Py 3.13."""
    @classmethod
    def listener(cls, *args, **kwargs):
        return lambda f: f

_commands_ns = MagicMock()
_commands_ns.Cog = _CogBase

_ext_mod = MagicMock()
_ext_mod.commands = _commands_ns

sys.modules["discord"] = MagicMock()
sys.modules["discord.ext"] = _ext_mod
sys.modules["discord.ext.commands"] = _commands_ns
sys.modules["discord.app_commands"] = MagicMock()

# aiosqlite is intentionally NOT mocked — real DB used.
# Other test files (test_blackjack, test_flow) put a MagicMock in sys.modules
# before this file loads when the full suite runs.  Evict any cached mock so
# Python imports the real aiosqlite package for this module.
for _key in [k for k in sys.modules if "aiosqlite" in k]:
    del sys.modules[_key]
if "cogs.makicoins" in sys.modules:
    del sys.modules["cogs.makicoins"]

from cogs.makicoins import CoinBalance  # noqa: E402

USER_ID = 9_001
OTHER_ID = 9_002


class TestCoinBalance(unittest.IsolatedAsyncioTestCase):
    """Each test gets a fresh CoinBalance with its own in-memory DB."""

    async def asyncSetUp(self):
        self.cog = CoinBalance(MagicMock())
        self.cog.db_path = ":memory:"
        await self.cog.init_db()

    async def asyncTearDown(self):
        await self.cog.cog_unload()

    # ── get_balance / update_balance ─────────────────────────────────────────

    async def test_get_balance_no_row_returns_zero(self):
        self.assertEqual(await self.cog.get_balance(USER_ID), 0)

    async def test_update_balance_creates_row(self):
        await self.cog.update_balance(USER_ID, 500)
        self.assertEqual(await self.cog.get_balance(USER_ID), 500)

    async def test_update_balance_accumulates(self):
        await self.cog.update_balance(USER_ID, 300)
        await self.cog.update_balance(USER_ID, 200)
        self.assertEqual(await self.cog.get_balance(USER_ID), 500)

    async def test_update_balance_subtracts(self):
        await self.cog.update_balance(USER_ID, 1000)
        await self.cog.update_balance(USER_ID, -300)
        self.assertEqual(await self.cog.get_balance(USER_ID), 700)

    async def test_balances_isolated_between_users(self):
        await self.cog.update_balance(USER_ID, 500)
        self.assertEqual(await self.cog.get_balance(OTHER_ID), 0)

    # ── apply_interest ───────────────────────────────────────────────────────

    async def test_apply_interest_on_zero_balance(self):
        interest = await self.cog.apply_interest(USER_ID)
        self.assertEqual(interest, 0)
        self.assertEqual(await self.cog.get_balance(USER_ID), 0)

    async def test_apply_interest_one_credit_on_thousand(self):
        # round(1000 * 0.001) = 1
        await self.cog.update_balance(USER_ID, 1000)
        interest = await self.cog.apply_interest(USER_ID)
        self.assertEqual(interest, 1)
        self.assertEqual(await self.cog.get_balance(USER_ID), 1001)

    async def test_apply_interest_fifty_on_fifty_thousand(self):
        await self.cog.update_balance(USER_ID, 50_000)
        interest = await self.cog.apply_interest(USER_ID)
        self.assertEqual(interest, 50)
        self.assertEqual(await self.cog.get_balance(USER_ID), 50_050)

    async def test_apply_interest_below_rounding_threshold(self):
        # round(100 * 0.001) = round(0.1) = 0
        await self.cog.update_balance(USER_ID, 100)
        interest = await self.cog.apply_interest(USER_ID)
        self.assertEqual(interest, 0)
        self.assertEqual(await self.cog.get_balance(USER_ID), 100)

    # ── update_daily_streak ──────────────────────────────────────────────────

    async def test_first_claim_streak_one_reward_400(self):
        reward, streak, interest = await self.cog.update_daily_streak(USER_ID)
        self.assertEqual(streak, 1)
        self.assertEqual(reward, 400)   # 400 + (1-1)*80

    async def test_claim_within_12h_blocked(self):
        await self._seed_daily(USER_ID, hours_ago=6, streak=1)
        result = await self.cog.update_daily_streak(USER_ID)
        self.assertEqual(result, (None, None, None))

    async def test_claim_just_after_12h_increments_streak(self):
        await self._seed_daily(USER_ID, hours_ago=13, streak=1)
        reward, streak, _ = await self.cog.update_daily_streak(USER_ID)
        self.assertEqual(streak, 2)
        self.assertEqual(reward, 480)   # 400 + (2-1)*80

    async def test_claim_after_36h_resets_streak_to_one(self):
        await self._seed_daily(USER_ID, hours_ago=37, streak=5)
        reward, streak, _ = await self.cog.update_daily_streak(USER_ID)
        self.assertEqual(streak, 1)
        self.assertEqual(reward, 400)

    async def test_reward_at_streak_3(self):
        await self._seed_daily(USER_ID, hours_ago=13, streak=2)
        reward, streak, _ = await self.cog.update_daily_streak(USER_ID)
        self.assertEqual(streak, 3)
        self.assertEqual(reward, 560)   # 400 + (3-1)*80

    async def test_reward_at_streak_5_is_max(self):
        await self._seed_daily(USER_ID, hours_ago=13, streak=4)
        reward, streak, _ = await self.cog.update_daily_streak(USER_ID)
        self.assertEqual(streak, 5)
        self.assertEqual(reward, 720)   # 400 + (5-1)*80

    async def test_reward_capped_beyond_streak_5(self):
        # Streak counter grows past 5 but reward formula uses min(streak, 5)
        await self._seed_daily(USER_ID, hours_ago=13, streak=5)
        reward, streak, _ = await self.cog.update_daily_streak(USER_ID)
        self.assertEqual(streak, 6)
        self.assertEqual(reward, 720)   # min(6,5)-1 = 4 → 400 + 4*80

    async def test_credits_added_to_balance_after_claim(self):
        reward, _, interest = await self.cog.update_daily_streak(USER_ID)
        balance = await self.cog.get_balance(USER_ID)
        self.assertEqual(balance, reward + interest)

    async def test_second_valid_claim_grows_balance(self):
        await self.cog.update_daily_streak(USER_ID)
        first_balance = await self.cog.get_balance(USER_ID)

        await self._overwrite_daily(USER_ID, hours_ago=13, streak=1)
        reward2, _, _ = await self.cog.update_daily_streak(USER_ID)

        second_balance = await self.cog.get_balance(USER_ID)
        self.assertGreaterEqual(second_balance, first_balance + reward2)

    # ── Helpers ──────────────────────────────────────────────────────────────

    async def _seed_daily(self, user_id: int, hours_ago: float, streak: int):
        ts = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
        async with self.cog.db_lock:
            await self.cog.db.execute(
                "INSERT INTO daily (user_id, last_claimed, streak) VALUES (?, ?, ?)",
                (user_id, ts, streak),
            )
            await self.cog.db.commit()

    async def _overwrite_daily(self, user_id: int, hours_ago: float, streak: int):
        ts = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
        async with self.cog.db_lock:
            await self.cog.db.execute(
                "INSERT INTO daily (user_id, last_claimed, streak) VALUES (?, ?, ?)"
                " ON CONFLICT(user_id) DO UPDATE SET last_claimed = ?, streak = ?",
                (user_id, ts, streak, ts, streak),
            )
            await self.cog.db.commit()


if __name__ == "__main__":
    unittest.main()
