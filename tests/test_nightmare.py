import asyncio
import unittest
import sys
import os
import random
from unittest.mock import MagicMock

# Add parent dir to path to import modules
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# ── Discord stubs ─────────────────────────────────────────────────────────────
# RuneDecipherGame(LayoutView) needs a real base class in Python 3.13.
# discord.NotFound must be a real exception class for the except clause.

class _LayoutViewStub:
    """Real stub for discord.ui.LayoutView."""
    def __init__(self, *args, **kwargs): pass
    def add_item(self, item): pass
    def clear_items(self): pass
    def stop(self): pass

class _DiscordNotFound(Exception):
    """Real stub for discord.NotFound so except clauses work."""

_discord_mod = MagicMock()
_discord_mod.NotFound = _DiscordNotFound

_ui_mod = MagicMock()
_ui_mod.LayoutView = _LayoutViewStub

sys.modules["discord"] = _discord_mod
sys.modules["discord.ui"] = _ui_mod
sys.modules["discord.app_commands"] = MagicMock()

# Evict any previously cached module that may have loaded with wrong stubs
for _k in [k for k in sys.modules if "runedecipher" in k]:
    del sys.modules[_k]

from cogs.game.minigames.runedecipher import RuneDecipherGame  # noqa: E402


class TestNightmareSystem(unittest.IsolatedAsyncioTestCase):

    async def test_runedecipher_logic(self):
        print("\nTesting Rune Decipher Logic...")

        # MockInteraction with all async methods needed by _safe_update
        class _MockResponse:
            def is_done(self): return False
            async def defer(self, **kwargs): pass
            async def send_message(self, *a, **kw): pass

        class MockInteraction:
            def __init__(self, user_id, custom_id=None):
                self.user = type('obj', (object,), {'id': user_id})()
                self.data = {'custom_id': custom_id}
                self.response = _MockResponse()

            async def edit_original_response(self, **kwargs): pass

        # Callbacks
        async def on_win(inter): print("Game Won!")
        async def on_loss(inter, seq): print(f"Game Lost! Seq: {seq}")

        # ── Initialization ────────────────────────────────────────────────────
        # Current implementation: pool=12, code_len=6, requires db_path arg
        game = RuneDecipherGame(12345, on_win, on_loss, ":memory:")
        self.assertEqual(len(game.pool), 12)
        self.assertEqual(len(game.secret), 6)

        secret = game.secret

        # ── Perfect-win path ──────────────────────────────────────────────────
        game.current_guess = secret[:]   # 6-rune perfect guess
        await game.submit_callback(MockInteraction(12345))
        self.assertTrue(game.finished)

    async def test_prestige_math(self):
        print("\nTesting Prestige Math...")
        # XP Buff: +10% per prestige
        base_xp = 20

        for p in range(0, 10):
            mult = 1 + (0.1 * p)
            gain = int(base_xp * mult)
            print(f"Prestige {p}: Mult {mult} -> Gain {gain}")
            if p == 0: self.assertEqual(gain, 20)
            if p == 1: self.assertEqual(gain, 22)
            if p == 5: self.assertEqual(gain, 30)

        # Cooldown: -1s per prestige, min 5s (Base 15s)
        for p in range(0, 15):
            reduction = min(10, p)
            cd = max(5, 15 - reduction)
            print(f"Prestige {p}: Reduction {reduction} -> Cooldown {cd}")
            if p == 0: self.assertEqual(cd, 15)
            if p == 5: self.assertEqual(cd, 10)
            if p >= 10: self.assertEqual(cd, 5)


if __name__ == '__main__':
    unittest.main()
