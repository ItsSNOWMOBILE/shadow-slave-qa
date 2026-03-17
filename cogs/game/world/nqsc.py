import time, random
import discord
from discord.ext import commands
from discord import Interaction, app_commands
from cogs.game.db.db import get_db
from cogs.game.data.balance import CONTRACT_NORMAL_MIN, CONTRACT_NORMAL_MAX

COOLDOWN = 20 * 3600  # 20 hours

class NQSC(commands.Cog):
    def __init__(self, bot): self.bot = bot

    @app_commands.command(name="contracts", description="Claim a daily NQSC contract payout.")
    async def contracts(self, interaction: Interaction):
        user_id = str(interaction.user.id)
        now = int(time.time())
        async with get_db() as db:
            row = await (await db.execute("SELECT last_contract_ts FROM users WHERE user_id=?", (user_id,))).fetchone()
            if not row:
                await db.execute("INSERT INTO users(user_id, last_contract_ts) VALUES (?, ?)", (user_id, 0))
                await db.commit()
                last = 0
            else:
                last = row[0]
            if now - last < COOLDOWN:
                remain = COOLDOWN - (now - last)
                hrs = remain // 3600
                mins = (remain % 3600) // 60
                return await interaction.response.send_message(f"Contract Board refresh in **{hrs}h {mins}m**.", ephemeral=True)

            reward = random.randint(CONTRACT_NORMAL_MIN, CONTRACT_NORMAL_MAX)
            await db.execute("UPDATE users SET shards=shards+?, last_contract_ts=? WHERE user_id=?", (reward, now, user_id))
            await db.commit()

        emb = discord.Embed(
            title="NQSC — Contract Board",
            description=f"You complete a city patrol and turn in your report.\n**Reward:** `{reward}` shards.",
            color=discord.Colour.from_rgb(180,170,140)
        )
        await interaction.response.send_message(embed=emb, ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(NQSC(bot))
