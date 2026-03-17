"""
Unit tests for cogs/flow.py

Tests the two pure-logic methods that do not touch Discord:
  - FlowCog.calculate_score(mpm, users, current_slowmode) -> float
  - FlowCog.get_stats() -> (float, int)

Key mocking concern (Python 3.13):
  Anything used as a *base class* must be a real Python type, not a MagicMock
  instance, otherwise the class definition produces a broken type and any
  __new__ call on it fails with issubclass() TypeError.

  Fixed by setting discord.ext.commands.Cog to a real stub class.
  tasks.loop stays as a MagicMock (the decorator result is stored as a class
  attribute; MagicMock().start() works fine).
"""

import os
import sys
import time
import unittest
from collections import deque
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── Discord stubs ─────────────────────────────────────────────────────────────

class _CogBase:
    """Real stub for commands.Cog including the @commands.Cog.listener() decorator."""
    @classmethod
    def listener(cls, *args, **kwargs):
        return lambda f: f

# discord.ext needs .commands.Cog to be a real class
_commands_ns = MagicMock()
_commands_ns.Cog = _CogBase

_ext_mod = MagicMock()
_ext_mod.commands = _commands_ns
_ext_mod.tasks = MagicMock()

sys.modules["discord"] = MagicMock()
sys.modules["discord.ext"] = _ext_mod
sys.modules["discord.ext.commands"] = _commands_ns
sys.modules["discord.ext.tasks"] = MagicMock()
sys.modules["discord.app_commands"] = MagicMock()
sys.modules["discord.ui"] = MagicMock()
sys.modules["aiosqlite"] = MagicMock()
sys.modules["core"] = MagicMock()
sys.modules["core.config"] = MagicMock()
sys.modules["helpers"] = MagicMock()

from cogs.flow import FlowCog  # noqa: E402


def _make_cog() -> FlowCog:
    """Return a FlowCog with a MagicMock bot (runs __init__ with no-op loop)."""
    # With _CogBase in the MRO, FlowCog is a real class.
    # tasks.loop is mocked so clean_data becomes a MagicMock; .start() is a no-op.
    return FlowCog(MagicMock())


# ─────────────────────────────────────────────────────────────────────────────
# calculate_score
# ─────────────────────────────────────────────────────────────────────────────

class TestCalculateScore(unittest.TestCase):

    def setUp(self):
        self.cog = _make_cog()

    def test_zero_traffic_gives_zero(self):
        self.assertEqual(self.cog.calculate_score(0, 0, 0), 0.0)

    def test_user_bonus_is_two_per_user(self):
        # score = (0 * scale) + (5 * 2.0) = 10
        self.assertAlmostEqual(self.cog.calculate_score(0, 5, 0), 10.0)

    def test_no_slowmode_scale_is_one(self):
        # scale = 1 + (0/15) = 1.0 → score = 20 * 1.0 = 20
        self.assertAlmostEqual(self.cog.calculate_score(20, 0, 0), 20.0)

    def test_scale_at_15s_slowmode(self):
        # scale = 1 + (15/15) = 2.0 → score = 10 * 2.0 = 20
        self.assertAlmostEqual(self.cog.calculate_score(10, 0, 15), 20.0)

    def test_scale_at_30s_slowmode(self):
        # scale = 1 + (30/15) = 3.0 → score = 10 * 3.0 = 30
        self.assertAlmostEqual(self.cog.calculate_score(10, 0, 30), 30.0)

    def test_higher_slowmode_produces_higher_score_same_mpm(self):
        low_sm = self.cog.calculate_score(10, 0, 5)
        high_sm = self.cog.calculate_score(10, 0, 30)
        self.assertGreater(high_sm, low_sm)

    def test_combined_mpm_users_slowmode(self):
        # 10 mpm, 3 users, 15s SM → (10 * 2.0) + (3 * 2.0) = 26
        self.assertAlmostEqual(self.cog.calculate_score(10, 3, 15), 26.0)

    def test_fractional_mpm(self):
        # Staff messages carry 0.25 weight, so MPM can be fractional
        score = self.cog.calculate_score(0.25, 0, 0)
        self.assertAlmostEqual(score, 0.25)


# ─────────────────────────────────────────────────────────────────────────────
# get_stats
# ─────────────────────────────────────────────────────────────────────────────

class TestGetStats(unittest.TestCase):

    def setUp(self):
        self.cog = _make_cog()
        # Reset the deque so each test starts empty
        self.cog.message_data = deque()

    def test_empty_deque_returns_zeros(self):
        mpm, users = self.cog.get_stats()
        self.assertEqual(mpm, 0.0)
        self.assertEqual(users, 0)

    def test_single_recent_message_counted(self):
        self.cog.message_data.append((time.time(), 111, 1.0))
        mpm, users = self.cog.get_stats()
        self.assertAlmostEqual(mpm, 1.0)
        self.assertEqual(users, 1)

    def test_old_message_excluded(self):
        # 61 seconds ago — outside the 60-second window
        self.cog.message_data.append((time.time() - 61, 111, 1.0))
        mpm, users = self.cog.get_stats()
        self.assertEqual(mpm, 0.0)
        self.assertEqual(users, 0)

    def test_same_user_multiple_messages_counted_once_for_users(self):
        now = time.time()
        for _ in range(3):
            self.cog.message_data.append((now, 111, 1.0))
        mpm, users = self.cog.get_stats()
        self.assertAlmostEqual(mpm, 3.0)   # All 3 weights summed
        self.assertEqual(users, 1)         # But only 1 unique user

    def test_multiple_distinct_users_all_counted(self):
        now = time.time()
        for uid in (111, 222, 333):
            self.cog.message_data.append((now, uid, 1.0))
        mpm, users = self.cog.get_stats()
        self.assertAlmostEqual(mpm, 3.0)
        self.assertEqual(users, 3)

    def test_staff_weight_applied(self):
        # Staff messages have 0.25 weight — appear as 1 user but 0.25 MPM
        self.cog.message_data.append((time.time(), 111, 0.25))
        mpm, users = self.cog.get_stats()
        self.assertAlmostEqual(mpm, 0.25)
        self.assertEqual(users, 1)

    def test_old_entry_stops_iteration(self):
        # Deque ordered oldest-first: [old, recent]
        # Reversed iteration: recent first → counted, then old → break
        old = time.time() - 61
        now = time.time()
        self.cog.message_data.append((old, 111, 1.0))
        self.cog.message_data.append((now, 222, 1.0))
        mpm, users = self.cog.get_stats()
        self.assertAlmostEqual(mpm, 1.0)
        self.assertEqual(users, 1)

    def test_message_just_inside_60s_window_included(self):
        # 59s ago is well within the <= 60s window
        self.cog.message_data.append((time.time() - 59, 111, 1.0))
        mpm, users = self.cog.get_stats()
        self.assertAlmostEqual(mpm, 1.0)


if __name__ == "__main__":
    unittest.main()
