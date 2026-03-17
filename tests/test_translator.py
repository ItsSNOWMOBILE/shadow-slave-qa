"""
Unit tests for parse_time() in cogs/translator.py

parse_time(s) is a pure function (regex + arithmetic, no Discord, no I/O).
All Discord and third-party dependencies are mocked; commands.Cog gets a real
stub class so that class Translation(commands.Cog) defines cleanly.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── Discord stubs ─────────────────────────────────────────────────────────────

class _CogBase:
    """Real stub for commands.Cog including the @commands.Cog.listener() decorator."""
    @classmethod
    def listener(cls, *args, **kwargs):
        return lambda f: f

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
sys.modules["aiohttp"] = MagicMock()
sys.modules["pytz"] = MagicMock()
sys.modules["deep_translator"] = MagicMock()
sys.modules["deep_translator"].GoogleTranslator = MagicMock()
sys.modules["core"] = MagicMock()
sys.modules["core.config"] = MagicMock()
sys.modules["helpers"] = MagicMock()

from cogs.translator import parse_time  # noqa: E402


class TestParseTime(unittest.TestCase):

    # ── Canonical unit names ─────────────────────────────────────────────────

    def test_seconds(self):
        self.assertEqual(parse_time("30 seconds"), 30)

    def test_minutes(self):
        self.assertEqual(parse_time("5 minutes"), 300)

    def test_hours(self):
        self.assertEqual(parse_time("2 hours"), 7200)

    def test_days(self):
        self.assertEqual(parse_time("1 day"), 86400)

    # ── Abbreviations ────────────────────────────────────────────────────────

    def test_seconds_abbreviations(self):
        self.assertEqual(parse_time("30s"), 30)
        self.assertEqual(parse_time("30sec"), 30)
        self.assertEqual(parse_time("30secs"), 30)

    def test_minutes_abbreviations(self):
        self.assertEqual(parse_time("5m"), 300)
        self.assertEqual(parse_time("5min"), 300)
        self.assertEqual(parse_time("5mins"), 300)

    def test_hours_abbreviations(self):
        self.assertEqual(parse_time("2h"), 7200)
        self.assertEqual(parse_time("2hr"), 7200)
        self.assertEqual(parse_time("2hrs"), 7200)

    def test_days_abbreviations(self):
        self.assertEqual(parse_time("1d"), 86400)
        self.assertEqual(parse_time("1days"), 86400)

    # ── Combined expressions ─────────────────────────────────────────────────

    def test_combined_day_hour_minute(self):
        self.assertEqual(parse_time("1 day 2 hours 30 minutes"), 86400 + 7200 + 1800)

    def test_combined_abbreviations(self):
        self.assertEqual(parse_time("2h 30m"), 7200 + 1800)

    def test_combined_day_and_seconds(self):
        self.assertEqual(parse_time("1d 45s"), 86400 + 45)

    # ── Comma handling ───────────────────────────────────────────────────────

    def test_comma_separated(self):
        # parse_time replaces commas with spaces before matching
        self.assertEqual(parse_time("1 day, 2 hours"), 86400 + 7200)

    def test_comma_no_space(self):
        self.assertEqual(parse_time("1d,30m"), 86400 + 1800)

    # ── Edge cases ───────────────────────────────────────────────────────────

    def test_empty_string_returns_zero(self):
        self.assertEqual(parse_time(""), 0)

    def test_no_time_tokens_returns_zero(self):
        self.assertEqual(parse_time("hello world"), 0)

    def test_large_value(self):
        self.assertEqual(parse_time("7 days"), 7 * 86400)

    def test_case_insensitive(self):
        self.assertEqual(parse_time("2H"), 7200)
        self.assertEqual(parse_time("1D"), 86400)
        self.assertEqual(parse_time("30S"), 30)

    def test_mixed_case(self):
        self.assertEqual(parse_time("1 Day 2 Hours"), 86400 + 7200)

    def test_repeated_same_unit_sums(self):
        # Both tokens are parsed and summed
        self.assertEqual(parse_time("1h 1h"), 7200)

    def test_minimum_timeout_is_one_hour(self):
        # _handle_self_timeout rejects < 3600s; verify parse produces a valid value
        self.assertGreaterEqual(parse_time("1 hour"), 3600)


if __name__ == "__main__":
    unittest.main()
