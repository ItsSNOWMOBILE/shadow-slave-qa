import discord
from discord.ext import commands
from typing import Set

from core.config import config
from helpers import get_role_id

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

# Defaults (Fallbacks if config is missing)
DEFAULT_FORUM_ID = 1116065885338206248
DEFAULT_EXEMPT_THREAD_ID = 1118514937824821278

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class FanficDiscussion(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.forum_channel_id = config.get("fanfic_forum_id", DEFAULT_FORUM_ID)
        self.exempt_thread_id = config.get("fanfic_exempt_thread_id", DEFAULT_EXEMPT_THREAD_ID)
        
        # Build the set of Staff Role IDs
        # This allows us to check permissions in O(1) time
        self.staff_role_ids: Set[int] = {
            get_role_id(key) for key in [
                "eman", "ticket_master", "mod", "senior_staff", "specialist", 
                "mod2", "fanart_mod", "reddit_mod", "fanart_mod_trial", 
                "ticketmaster_trial", "mod_trial", "reddit_trial"
            ]
        }
        # Filter out 0s if a role key is missing in config
        self.staff_role_ids.discard(0)

    def is_staff(self, member: discord.Member) -> bool:
        """Efficiently check if a member is staff or admin."""
        if not member:
            return False
        if member.guild_permissions.administrator:
            return True
        
        # Check against cached ID set
        return any(role.id in self.staff_role_ids for role in member.roles)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # 1. Ignore bots and empty messages
        if message.author.bot or not message.guild:
            return

        # 2. Check Context: Must be a Thread
        if not isinstance(message.channel, discord.Thread):
            return

        # 3. Check Parent Channel (Fail fast)
        if message.channel.parent_id != self.forum_channel_id:
            return

        # 4. Check Exemptions
        if message.channel.id == self.exempt_thread_id:
            return

        # 5. Check Author Permissions
        # Allow Thread Starter (OP)
        if message.author.id == message.channel.owner_id:
            return

        # Allow Staff
        if self.is_staff(message.author):
            return

        # 6. Unauthorized: Delete
        try:
            await message.delete()
        except (discord.Forbidden, discord.HTTPException):
            pass

async def setup(bot):
    await bot.add_cog(FanficDiscussion(bot))