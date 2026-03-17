import time

import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

COOLDOWN_SECONDS = 12 * 60 * 60  # 12 hours


class Reputation(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db_path = "data/maki.db"
        # In-memory cooldown tracking: {giver_id: timestamp_of_last_use}
        self.cooldowns: dict[int, float] = {}

    async def cog_load(self):
        await self.create_table()

    async def create_table(self):
        """Creates the reputation table if it does not already exist."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS reputation (
                    user_id INTEGER PRIMARY KEY,
                    rep INTEGER DEFAULT 0
                )
                """
            )
            await db.commit()

    async def update_reputation(self, target_id: int):
        """Inserts a record if missing and increments the reputation point for target_id."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO reputation (user_id, rep) VALUES (?, 1) ON CONFLICT(user_id) DO UPDATE SET rep = rep + 1",
                (target_id,),
            )
            await db.commit()

    @app_commands.command(
        name="reputation",
        description="Give a reputation point to someone else."
    )
    async def reputation(self, interaction: discord.Interaction, user: discord.User):
        giver = interaction.user

        if user.id == giver.id:
            await interaction.response.send_message(
                "You cannot give a reputation point to yourself!",
                ephemeral=True,
            )
            return

        now = time.time()
        last_used = self.cooldowns.get(giver.id)
        if last_used is not None:
            elapsed = now - last_used
            if elapsed < COOLDOWN_SECONDS:
                expiration_timestamp = int(last_used + COOLDOWN_SECONDS)
                await interaction.response.send_message(
                    f"You can only give a reputation point every 12 hours. "
                    f"Please wait until <t:{expiration_timestamp}:F> to give another point.",
                    ephemeral=True,
                )
                return

        await self.update_reputation(user.id)
        self.cooldowns[giver.id] = now

        await interaction.response.send_message(
            f":star2: **| <@{giver.id}> gave <@{user.id}> a reputation point!**"
        )

async def setup(bot):
    await bot.add_cog(Reputation(bot))
