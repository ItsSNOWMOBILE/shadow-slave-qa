import unittest
from unittest.mock import MagicMock, patch
import asyncio
import os
import sys
import types as _types

# Add project root to path
sys.path.insert(0, os.getcwd())

# ── Discord stubs (Python 3.13: base classes must be real types) ──────────────

class _CogBase:
    """Real stub for commands.Cog — avoids MagicMock MRO breakage in Py 3.13."""
    @classmethod
    def listener(cls, *args, **kwargs):
        return lambda f: f

class _LayoutViewStub:
    """Real stub for discord.ui.LayoutView."""
    def __init__(self, *args, **kwargs): pass
    def add_item(self, item): pass
    def clear_items(self): pass
    def stop(self): pass

class _DiscordNotFound(Exception):
    """Real stub for discord.NotFound so except clauses work."""

class _TextChannelStub:
    """Real stub for discord.TextChannel — used in isinstance checks."""

class _ThreadStub:
    """Real stub for discord.Thread — used in isinstance checks."""

_commands_ns = MagicMock()
_commands_ns.Cog = _CogBase

_ext_mod = MagicMock()
_ext_mod.commands = _commands_ns

_ui_mod = MagicMock()
_ui_mod.LayoutView = _LayoutViewStub

_core_db_mod = MagicMock()
_core_mod = MagicMock()
_core_mod.database = _core_db_mod

# helpers must expose is_staff via __all__ so "from helpers import *" defines it
_helpers_mod = _types.ModuleType("helpers")
_helpers_mod.is_staff = MagicMock(return_value=True)
_helpers_mod.__all__ = ["is_staff"]

_discord_mod = MagicMock()
_discord_mod.NotFound = _DiscordNotFound
_discord_mod.TextChannel = _TextChannelStub
_discord_mod.Thread = _ThreadStub

sys.modules["discord"] = _discord_mod
sys.modules["discord.ext"] = _ext_mod
sys.modules["discord.ext.commands"] = _commands_ns
sys.modules["discord.ui"] = _ui_mod
sys.modules["discord.app_commands"] = MagicMock()
sys.modules["aiosqlite"] = MagicMock()
sys.modules["core"] = _core_mod
sys.modules["core.database"] = _core_db_mod
sys.modules["helpers"] = _helpers_mod

# Evict any cached tickets module that loaded with a broken helpers mock
for _k in [k for k in sys.modules if k.startswith("cogs.staff.tickets")]:
    del sys.modules[_k]

import discord
from cogs.staff.tickets import TicketCog, TicketType, TicketConfig, TicketPanelLayout


# Primitive Async Mock to bypass unittest.mock issues
class AsyncMockFunc:
    def __init__(self, return_value=None):
        self.return_value = return_value
        self.called = False
        self.call_args = None
        self.call_count = 0

    async def __call__(self, *args, **kwargs):
        self.called = True
        self.call_count += 1
        self.call_args = (args, kwargs)
        return self.return_value

    def assert_called_once(self):
        if self.call_count != 1:
            raise AssertionError(f"Expected 1 call, got {self.call_count}")

    def assert_called_with(self, *args, **kwargs):
        if self.call_args != (args, kwargs):
            raise AssertionError(f"Args mismatch. Got {self.call_args}, expected {(args, kwargs)}")


class TestTicketsFunctional(unittest.TestCase):
    def setUp(self):
        self.bot = MagicMock()
        self.bot.loop = asyncio.new_event_loop()

        self.db_patcher = patch('cogs.staff.tickets.TicketDB')
        self.MockTicketDB = self.db_patcher.start()
        self.mock_db_instance = self.MockTicketDB.return_value

        # Replace async methods with custom primitive mock
        self.mock_db_instance.connect = AsyncMockFunc()
        self.mock_db_instance.get_next_ticket_number = AsyncMockFunc(return_value=1)
        self.mock_db_instance.has_open_ticket = AsyncMockFunc(return_value=False)
        self.mock_db_instance.create_ticket = AsyncMockFunc(return_value=1)
        self.mock_db_instance.get_ticket_by_thread = AsyncMockFunc(return_value=None)
        self.mock_db_instance.update_ticket_status = AsyncMockFunc()
        self.mock_db_instance.update_log_message_id = AsyncMockFunc()
        self.mock_db_instance.get_previous_tickets = AsyncMockFunc(return_value=[])
        self.mock_db_instance.log_message = AsyncMockFunc(return_value=1)

        self.cog = TicketCog(self.bot)
        self.cog.cfg = TicketConfig()

    def tearDown(self):
        self.db_patcher.stop()
        self.bot.loop.close()

    def test_create_ticket_flow(self):
        async def run_test():
            interaction = MagicMock()
            interaction.guild = MagicMock()
            interaction.user = MagicMock()
            interaction.user.id = 12345
            interaction.user.name = "TestUser"

            # create_ticket defers first, then uses followup
            interaction.response.defer = AsyncMockFunc()
            interaction.followup.send = AsyncMockFunc()

            # Channel must pass isinstance(channel, (TextChannel, Thread))
            mock_channel = _TextChannelStub()
            mock_thread = MagicMock()
            mock_thread.id = 999
            mock_thread.mention = "<#999>"
            mock_thread.add_user = AsyncMockFunc()
            mock_thread.send = AsyncMockFunc()

            mock_channel.create_thread = AsyncMockFunc(return_value=mock_thread)

            interaction.channel = mock_channel
            interaction.guild.get_channel.return_value = mock_channel

            await self.cog.create_ticket(interaction, interaction.user, "Help me", TicketType.GENERAL)

            # Thread should have been created
            self.assertTrue(mock_channel.create_thread.called,
                            "create_thread was not called")
            _, kwargs = mock_channel.create_thread.call_args
            self.assertIn("General", kwargs.get('name', ''),
                          f"Thread name unexpected: {kwargs.get('name')}")

            # DB should have recorded the ticket
            self.assertTrue(self.mock_db_instance.create_ticket.called,
                            "create_ticket DB call was not made")

            # Followup confirmation sent
            self.assertTrue(interaction.followup.send.called,
                            "followup.send was not called")

        asyncio.run(run_test())

    def test_create_ticket_already_open(self):
        async def run_test():
            interaction = MagicMock()
            interaction.user = MagicMock()
            interaction.user.id = 12345
            interaction.data = {"custom_id": "create_ticket_general"}

            # Setup DB to return True for open ticket check
            self.mock_db_instance.has_open_ticket = AsyncMockFunc(return_value=True)
            self.cog.db.has_open_ticket = self.mock_db_instance.has_open_ticket

            interaction.response.send_message = AsyncMockFunc()
            interaction.response.send_modal = AsyncMockFunc()

            # TicketPanelLayout.create_callback contains the "already open" gate
            panel = TicketPanelLayout(self.cog)
            await panel.create_callback(interaction)

            # Rejection message must be sent
            self.assertTrue(interaction.response.send_message.called,
                            "Did not send rejection message")
            sent_text = interaction.response.send_message.call_args[0][0]
            self.assertIn("already have an open ticket", sent_text)

            # Modal must NOT have been opened
            self.assertFalse(interaction.response.send_modal.called,
                             "Should not have sent modal")

        asyncio.run(run_test())

    def test_close_ticket_flow(self):
        async def run_test():
            mock_thread = MagicMock()
            mock_thread.id = 999
            mock_thread.delete = AsyncMockFunc()

            closer = MagicMock()
            closer.mention = "@Closer"

            # Row needs all columns that close_ticket reads
            self.mock_db_instance.get_ticket_by_thread = AsyncMockFunc(return_value={
                "id": 10,
                "ticket_number": 1,
                "ticket_type": "General",
                "user_id": 12345,
                "status": "open",
                "thread_id": 999,
                "mirrored_thread_id": None,
            })
            self.cog.db.get_ticket_by_thread = self.mock_db_instance.get_ticket_by_thread

            self.cog.transcripts = MagicMock()
            self.cog.transcripts.generate = AsyncMockFunc(return_value=("http://url", "preview"))

            # Log channel must pass isinstance(log_ch, (TextChannel, Thread))
            mock_log_channel = _TextChannelStub()
            mock_log_channel.send = AsyncMockFunc(return_value=MagicMock())
            self.cog.bot.get_channel.return_value = mock_log_channel

            # finalize() fetches the thread fresh via bot.fetch_channel; return
            # mock_thread so that await t.delete() uses the already-stubbed AsyncMockFunc
            self.cog.bot.fetch_channel = AsyncMockFunc(return_value=mock_thread)

            await self.cog.close_ticket(mock_thread, closer)

            # Status must have been updated in the DB
            self.mock_db_instance.update_ticket_status.assert_called_with(10, "closed")

            # Log channel must have received the closure embed
            self.assertTrue(mock_log_channel.send.called,
                            "Log message was not sent")

        asyncio.run(run_test())


if __name__ == '__main__':
    unittest.main()
