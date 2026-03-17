import time
import discord
from discord.ext import commands
from discord import Interaction, app_commands

# 60 minutes day, 60 minutes night loop (change as desired)
PHASE_LENGTH = 60 * 60

def phase_now() -> str:
    epoch = int(time.time())
    slot = (epoch // PHASE_LENGTH) % 2
    return "Day" if slot == 0 else "Night"

class Cycle(commands.Cog):
    def __init__(self, bot): self.bot = bot

    @app_commands.command(name="timephase", description="Shows the current world phase: Day or Night.")
    async def timephase(self, interaction: Interaction):
        ph = phase_now()
        await interaction.response.send_message(f"Current phase: **{ph}**", ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(Cycle(bot))
