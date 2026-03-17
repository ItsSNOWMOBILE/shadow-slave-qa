
import unittest
from unittest.mock import MagicMock
import asyncio
import os
import sys

sys.path.insert(0, os.getcwd())

# ── Discord stubs (Python 3.13: commands.Cog must be a real class) ────────────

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
sys.modules["discord.ui"] = MagicMock()
sys.modules["discord.utils"] = MagicMock()

import discord
from cogs.community.giveaway import Giveaway

class AsyncMockFunc:
    def __init__(self, return_value=None):
        self.return_value = return_value
        self.called = False
        self.call_args = None
    async def __call__(self, *args, **kwargs):
        self.called = True
        self.call_args = (args, kwargs)
        return self.return_value
    def assert_called_with(self, *args, **kwargs):
        if self.call_args != (args, kwargs):
             raise AssertionError(f"Args mismatch. Got {self.call_args}, expected {(args, kwargs)}")
    def assert_called_once(self):
        if not self.called: raise AssertionError("Not called")

class TestGiveaway(unittest.TestCase):
    def setUp(self):
        self.bot = MagicMock()
        self.bot.loop = asyncio.new_event_loop()
        self.cog = Giveaway(self.bot)
        
        self.cog.giveaways = {
            "123": {
                "channel_id": 1,
                "message_id": 2,
                "end_time": "2030-01-01T00:00:00",
                "winners": 1,
                "prize": "Test Prize",
                "participants": [101, 102, 103]
            }
        }
        self.cog.save_giveaways = MagicMock()

    def tearDown(self):
        self.bot.loop.close()

    def test_end_giveaway(self):
        async def run():
            channel = MagicMock()
            channel.send = AsyncMockFunc()
            self.bot.get_channel.return_value = channel
            
            msg = MagicMock()
            msg.edit = AsyncMockFunc()
            channel.fetch_message = AsyncMockFunc(return_value=msg)
            
            await self.cog.end_giveaway("123", 0)
            
            self.bot.get_channel.assert_called_with(1)
            msg.edit.assert_called_with(view=None)
            channel.send.assert_called_once()
            
        asyncio.run(run())

if __name__ == "__main__":
    unittest.main()
