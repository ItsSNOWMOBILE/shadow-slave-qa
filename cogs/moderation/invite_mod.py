import os

import aiosqlite
import discord
from discord import app_commands, Interaction
from discord.ext import commands

from helpers import is_hstaff
from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

DB_PATH = config.get("invite_db_path", "data/invite_control.db")
LOG_CHANNEL_ID = config.get("log_channel_id", 1092377807532863539)

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class InviteControlCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        await self._setup_database()

    async def _setup_database(self):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS forbidden_users (
                    guild_id INTEGER,
                    user_id INTEGER,
                    PRIMARY KEY (guild_id, user_id)
                )
            """)
            await db.commit()

    # ────────────────────────────────────────────────────────────────────────────────
    # Commands
    # ────────────────────────────────────────────────────────────────────────────────

    flag_group = app_commands.Group(name="flag", description="Flag a message or user for staff review.")

    @flag_group.command(name="invite", description="Flag a user from creating invites.")
    @app_commands.check(is_hstaff)
    @app_commands.describe(user="The user to flag")
    async def flag_invite(self, interaction: Interaction, user: discord.User):
        """
        Prevents a user from creating invites. Existing invites are not deleted immediately,
        but new ones trigger an alert and deletion.
        """
        guild_id = interaction.guild.id
        user_id = user.id

        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT 1 FROM forbidden_users WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id)
            ) as cursor:
                exists = await cursor.fetchone()

            if exists:
                return await interaction.response.send_message(
                    f"⚠️ {user.mention} is already flagged from creating invites.", ephemeral=True
                )

            await db.execute(
                "INSERT INTO forbidden_users (guild_id, user_id) VALUES (?, ?)",
                (guild_id, user_id)
            )
            await db.commit()

        await interaction.response.send_message(
            f"🚫 {user.mention} has been flagged. Any new invites they create will be auto-deleted.",
            ephemeral=True
        )

    @flag_group.command(name="uninvite", description="Allow a user to create invites again.")
    @app_commands.check(is_hstaff)
    @app_commands.describe(user="The user to unflag")
    async def unflag_invite(self, interaction: Interaction, user: discord.User):
        """Removes the invite ban from a user."""
        guild_id = interaction.guild.id
        user_id = user.id

        async with aiosqlite.connect(DB_PATH) as db:
            cursor = await db.execute(
                "DELETE FROM forbidden_users WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id)
            )
            await db.commit()
            deleted = cursor.rowcount

        if deleted > 0:
            await interaction.response.send_message(f"✅ {user.mention} is no longer flagged.", ephemeral=True)
        else:
            await interaction.response.send_message(f"ℹ️ {user.mention} was not flagged.", ephemeral=True)

    # ────────────────────────────────────────────────────────────────────────────────
    # Event Listener
    # ────────────────────────────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        """Checks if the invite creator is forbidden and deletes the invite if so."""
        if not invite.guild or not invite.inviter:
            return

        guild = invite.guild
        inviter = invite.inviter

        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT 1 FROM forbidden_users WHERE guild_id = ? AND user_id = ?",
                (guild.id, inviter.id)
            ) as cursor:
                is_forbidden = await cursor.fetchone()

        if is_forbidden:
            try:
                await invite.delete(reason="User is flagged from creating invites")

                log_channel = guild.get_channel(LOG_CHANNEL_ID)
                if not log_channel:
                    try:
                        log_channel = await guild.fetch_channel(LOG_CHANNEL_ID)
                    except discord.NotFound:
                        pass

                if log_channel:
                    embed = discord.Embed(
                        title="🚫 Forbidden Invite Deleted",
                        description=f"**User:** {inviter.mention} (`{inviter.id}`)\n**Code:** `{invite.code}`",
                        color=discord.Color.red(),
                        timestamp=discord.utils.utcnow()
                    )
                    embed.set_author(name=inviter.name, icon_url=inviter.display_avatar.url)
                    embed.set_footer(text="Auto-Moderation")
                    await log_channel.send(embed=embed)

            except discord.Forbidden:
                pass
            except Exception as e:
                print(f"[InviteControl] Error handling invite {invite.code}: {e}")


async def setup(bot):
    await bot.add_cog(InviteControlCog(bot))
