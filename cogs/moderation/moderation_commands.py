import discord
from discord import app_commands, Interaction
from discord.ext import commands
import aiosqlite

from core.config import config


class ModerationCommandsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db_path = "data/roles.db"

    async def cog_load(self):
        await self.setup_freezenick_table()

    async def setup_freezenick_table(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS frozen_nicks (
                    user_id INTEGER PRIMARY KEY,
                    frozen_nick TEXT
                )
            """)
            await db.commit()

    def has_moderation_permissions(self, member: discord.Member) -> bool:
        if member.guild_permissions.administrator:
            return True
        allowed_role_ids = {
            config.get_role_id("mod"),
            config.get_role_id("mod2"),
            config.get_role_id("senior_staff"),
            config.get_role_id("specialist"),
        }
        allowed_role_ids.discard(0)  # Remove any unresolved (zero) IDs
        return any(role.id in allowed_role_ids for role in member.roles)

    # Group command for /nick
    nick_group = app_commands.Group(name="nick", description="Freeze or unfreeze user nicknames.")

    @nick_group.command(name="freeze", description="Freeze a user's nickname to prevent changes.")
    @app_commands.describe(user="The user to freeze", nickname="The nickname to freeze them as")
    async def freeze_nick(
        self,
        interaction: Interaction,
        user: discord.Member,
        nickname: str = None
    ):
        if not self.has_moderation_permissions(interaction.user):
            await interaction.response.send_message("You don't have permission to use this command.", ephemeral=True)
            return

        try:
            if user.id == interaction.guild.owner_id:
                await interaction.response.send_message("You cannot freeze the server owner's nickname.", ephemeral=True)
                return

            frozen_nick = nickname or user.nick or user.name

            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("INSERT OR REPLACE INTO frozen_nicks (user_id, frozen_nick) VALUES (?, ?)", (user.id, frozen_nick))
                await db.commit()

            await user.edit(nick=frozen_nick, reason="Nickname frozen by staff.")
            await interaction.response.send_message(f"{user.mention}'s nickname has been frozen as `{frozen_nick}`.", ephemeral=True)

        except Exception as e:
            await interaction.response.send_message(f"Error freezing nickname: {e}", ephemeral=True)

    @nick_group.command(name="unfreeze", description="Allow a user to change their nickname again.")
    @app_commands.describe(user="The user to unfreeze")
    async def unfreeze_nick(
        self,
        interaction: Interaction,
        user: discord.Member
    ):
        if not self.has_moderation_permissions(interaction.user):
            await interaction.response.send_message("You don't have permission to use this command.", ephemeral=True)
            return

        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("DELETE FROM frozen_nicks WHERE user_id = ?", (user.id,))
                await db.commit()
            
            await interaction.response.send_message(f"{user.mention} is now allowed to change their nickname.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error unfreezing nickname: {e}", ephemeral=True)


    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        try:
            if before.nick != after.nick and not after.bot:
                async with aiosqlite.connect(self.db_path) as db:
                    async with db.execute("SELECT frozen_nick FROM frozen_nicks WHERE user_id = ?", (after.id,)) as cursor:
                        result = await cursor.fetchone()
                
                if result:
                    frozen_nick = result[0]
                    if after.nick != frozen_nick:
                        await after.edit(nick=frozen_nick, reason="Nickname reset due to freeze.")
        except Exception:
            pass  # Silent fail

async def setup(bot):
    await bot.add_cog(ModerationCommandsCog(bot))
