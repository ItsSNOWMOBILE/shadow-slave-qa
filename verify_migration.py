
import asyncio
import sys
import os
from unittest.mock import MagicMock

# Mock discord.py components to allow loading without a real connection
sys.modules["discord"] = MagicMock()
sys.modules["discord.ext"] = MagicMock()
sys.modules["discord.ext.commands"] = MagicMock()
sys.modules["discord.app_commands"] = MagicMock()
sys.modules["discord.ui"] = MagicMock()
sys.modules["discord.utils"] = MagicMock()

import discord
from discord.ext import commands

# Mock the Bot
class MockBot:
    def __init__(self):
        self.extensions = {}
        self.loop = asyncio.new_event_loop()
        self.user = MagicMock()
        self.user.id = 123456789
        self.event = MagicMock()
        self.add_cog = MagicMock()
        self.load_extension = MagicMock()
        
    def get_guild(self, id):
        return MagicMock()

async def verify_import(module_name):
    print(f"Testing import of {module_name}...", end=" ")
    try:
        __import__(module_name)
        print("✅ OK")
        return True
    except Exception as e:
        print(f"❌ FAILED: {e}")
        return False

async def main():
    # List of migrated cogs to verify
    cogs = [
        "cogs.invite_mod",
        "cogs.rolepersistence",
        "cogs.slasherrors",
        "cogs.nsfw_check",
        "cogs.tickets",
        "cogs.level",
        "cogs.giveaway",
        "cogs.moderationlogs",
        "cogs.blackjack",
        "cogs.tto",
        "cogs.rps",
        "cogs.snake",
        "cogs.game.core.progression",
        "cogs.game.core.inventory",
        "cogs.game.core.echoes",
        "cogs.game.core.nightmare",
        "cogs.game.combat.pve",
        "cogs.game.combat.pvp",
        "cogs.game.economy.shop",
        "cogs.game.world.cycle",
        "cogs.game.world.dreamscape",
        "cogs.game.world.forgotten_shore",
        "cogs.game.world.forgotten_shore_explore",
        "cogs.game.world.nqsc",
        "cogs.mordret",
        "cogs.guildguides",
        "cogs.classroles",
        "cogs.claim"
    ]
    
    # Add root to path
    sys.path.insert(0, os.getcwd())
    
    success_count = 0
    for cog in cogs:
        if await verify_import(cog):
            success_count += 1
            
    print(f"\nVerification Results: {success_count}/{len(cogs)} cogs imported successfully.")

if __name__ == "__main__":
    asyncio.run(main())
