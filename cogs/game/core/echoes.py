import json
import discord
from discord.ext import commands
from discord import Interaction, app_commands
from cogs.game.db.db import get_db

class Echoes(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # Create a group for the echo commands
    echo_group = app_commands.Group(name="echo", description="Manage Echoes: list, summon, and dismiss companions.")

    @echo_group.command(name="list", description="View your Echoes.")
    async def echo_list(self, interaction: Interaction):
        user_id = str(interaction.user.id)
        async with get_db() as db:
            cur = await db.execute("""
                SELECT d.echo_id, d.name, d.rank, d.class, e.active
                FROM echoes e JOIN echo_defs d ON e.echo_id = d.echo_id
                WHERE e.user_id=? ORDER BY d.rank ASC
            """, (user_id,))
            rows = await cur.fetchall()

        if not rows:
            return await interaction.response.send_message("You don't own any Echoes yet. Defeat tougher nightmares!", ephemeral=True)

        lines = []
        for echo_id, name, rank, cls, active in rows:
            mark = "✅" if active else "—"
            lines.append(f"`{echo_id}` • **{name}** ({rank} {cls}) [{mark}]")
        emb = discord.Embed(title="Echoes", description="\n".join(lines), color=discord.Colour.dark_gold())
        emb.set_footer(text="Use /echo summon <echo_id> or /echo dismiss")
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @echo_group.command(name="summon", description="Summon an Echo by its echo_id.")
    @app_commands.describe(echo_id="The ID of the Echo to summon")
    async def echo_summon(self, interaction: Interaction, echo_id: int):
        user_id = str(interaction.user.id)
        async with get_db() as db:
            # verify ownership
            row = await (await db.execute("SELECT 1 FROM echoes WHERE user_id=? AND echo_id=?", (user_id, echo_id))).fetchone()
            if not row:
                return await interaction.response.send_message("You don't own that Echo.", ephemeral=True)

            await db.execute("UPDATE echoes SET active=0 WHERE user_id=?", (user_id,))
            await db.execute("UPDATE echoes SET active=1 WHERE user_id=? AND echo_id=?", (user_id, echo_id))
            await db.commit()

            name_row = await (await db.execute("SELECT name FROM echo_defs WHERE echo_id=?", (echo_id,))).fetchone()
            name = name_row[0] if name_row else f"Echo {echo_id}"

        await interaction.response.send_message(f"Summoned **{name}**.", ephemeral=True)

    @echo_group.command(name="dismiss", description="Dismiss your active Echo.")
    async def echo_dismiss(self, interaction: Interaction):
        user_id = str(interaction.user.id)
        async with get_db() as db:
            await db.execute("UPDATE echoes SET active=0 WHERE user_id=?", (user_id,))
            await db.commit()
        await interaction.response.send_message("Your Echo fades away.", ephemeral=True)

    @echo_group.command(name="catalogue", description="View ALL available Echoes that can drop.")
    async def echo_catalogue(self, interaction: Interaction):
        """Shows all echo definitions for farming reference."""
        async with get_db() as db:
            cur = await db.execute("SELECT echo_id, name, rank, class FROM echo_defs ORDER BY rank, name")
            rows = await cur.fetchall()

        if not rows:
            return await interaction.response.send_message("No Echoes defined in the database.", ephemeral=True)

        lines = []
        for echo_id, name, rank, cls in rows:
            lines.append(f"`{echo_id}` • **{name}** — {rank} {cls}")
        
        emb = discord.Embed(
            title="📖 Echo Catalogue",
            description="\n".join(lines[:25]),  # Limit to 25 for embed safety
            color=discord.Colour.gold()
        )
        if len(rows) > 25:
            emb.set_footer(text=f"Showing 25/{len(rows)} Echoes")
        else:
            emb.set_footer(text=f"Total: {len(rows)} Echoes")
        await interaction.response.send_message(embed=emb, ephemeral=True)

    # --- Memory Commands ---
    memory_group = app_commands.Group(name="memory", description="Manage Memories: view available drops and your collection.")

    @memory_group.command(name="catalogue", description="View ALL available Memories that can drop or be purchased.")
    async def memory_catalogue(self, interaction: Interaction):
        """Shows all memory definitions for farming/shopping reference."""
        async with get_db() as db:
            cur = await db.execute("SELECT item_id, name, rank, slot, price FROM memories ORDER BY rank, name")
            rows = await cur.fetchall()

        if not rows:
            return await interaction.response.send_message("No Memories defined in the database.", ephemeral=True)

        lines = []
        for item_id, name, rank, slot, price in rows:
            price_str = f"💰{price}" if price else "🎁 Drop Only"
            lines.append(f"`{item_id}` • **{name}** — {rank} [{slot}] {price_str}")
        
        emb = discord.Embed(
            title="📖 Memory Catalogue",
            description="\n".join(lines[:25]),  # Limit to 25 for embed safety
            color=discord.Colour.purple()
        )
        if len(rows) > 25:
            emb.set_footer(text=f"Showing 25/{len(rows)} Memories")
        else:
            emb.set_footer(text=f"Total: {len(rows)} Memories")
        await interaction.response.send_message(embed=emb, ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(Echoes(bot))
