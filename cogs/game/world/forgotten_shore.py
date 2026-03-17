import random
import discord
from discord.ext import commands
from discord import Interaction, app_commands
from cogs.game.db.db import get_db
from cogs.game.combat.pve import PVE, ENEMIES_FS
from cogs.game.ui.embeds import zone_color

class ForgottenShore(commands.Cog):
    def __init__(self, bot): self.bot = bot

    shore_group = app_commands.Group(name="shore", description="Travel, explore, and hunt at the Forgotten Shore.")

    @shore_group.command(name="info", description="Info about Forgotten Shore.")
    async def shore_info(self, interaction: Interaction):
        emb = discord.Embed(
            title="Forgotten Shore",
            description=(
                "`/shore travel <destination>` — Travel between zones\n"
                "`/shore explore` — Explore the shore (events & encounters)\n"
                "`/shore hunt` — Hunt a nightmare creature"
            ),
            color=zone_color("Forgotten Shore")
        )
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @shore_group.command(name="travel", description="Travel between NQSC, Dreamscape, and the Forgotten Shore.")
    @app_commands.describe(destination="Where to go")
    @app_commands.choices(destination=[
        app_commands.Choice(name="NQSC", value="NQSC"),
        app_commands.Choice(name="Dreamscape", value="Dreamscape"),
        app_commands.Choice(name="Forgotten Shore", value="Forgotten Shore")
    ])
    async def travel(self, interaction: Interaction, destination: app_commands.Choice[str]):
        dest_val = destination.value
        async with get_db() as db:
            await db.execute("UPDATE users SET location=? WHERE user_id=?", (dest_val, str(interaction.user.id)))
            await db.commit()
        color = zone_color(dest_val)
        emb = discord.Embed(title="Travel", description=f"You arrive at **{dest_val}**.", color=color)
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @shore_group.command(name="explore", description="Explore the Forgotten Shore (events & encounters).")
    async def explore(self, interaction: Interaction):
        async with get_db() as db:
            row = await (await db.execute("SELECT location FROM users WHERE user_id=?", (str(interaction.user.id),))).fetchone()
        if not row or row[0] != "Forgotten Shore":
            return await interaction.response.send_message("Travel to **Forgotten Shore** first with `/shore travel`.", ephemeral=True)

        event = random.choice(["cache","encounter","encounter","ambush"])
        if event == "cache":
            shards = random.randint(10, 20)
            async with get_db() as db:
                await db.execute("UPDATE users SET shards=shards+? WHERE user_id=?", (shards, str(interaction.user.id)))
                await db.commit()
            emb = discord.Embed(title="Shore Exploration", description=f"You find a hidden cache.\n**Loot:** +{shards} shards", color=zone_color("Forgotten Shore"))
            return await interaction.response.send_message(embed=emb)

        enemy = random.choice(ENEMIES_FS)
        pve: PVE = self.bot.get_cog("PVE")
        return await pve.start_fight(interaction, enemy)

    @shore_group.command(name="hunt", description="Hunt a nightmare creature (quick fight).")
    async def hunt(self, interaction: Interaction):
        enemy = random.choice(ENEMIES_FS)
        pve: PVE = self.bot.get_cog("PVE")
        return await pve.start_fight(interaction, enemy)

async def setup(bot: commands.Bot):
    await bot.add_cog(ForgottenShore(bot))
