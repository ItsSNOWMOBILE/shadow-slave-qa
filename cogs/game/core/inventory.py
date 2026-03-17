import json
import discord
from discord.ext import commands
from discord import Interaction, app_commands
from cogs.game.db.db import get_db

class Inventory(commands.Cog):
    def __init__(self, bot): self.bot = bot

    @app_commands.command(name="inventory", description="View your Memories and equipment.")
    async def inventory(self, interaction: Interaction):
        user_id = str(interaction.user.id)
        async with get_db() as db:
            cur = await db.execute("""
              SELECT inv.item_id, inv.equipped_slot, m.name, m.slot, m.rank, m.stats_json
              FROM inventory inv JOIN memories m ON inv.item_id=m.item_id
              WHERE inv.user_id=? ORDER BY m.slot ASC, m.rank ASC
            """, (user_id,))
            rows = await cur.fetchall()

        if not rows:
            return await interaction.response.send_message("**Inventory empty.** Hunt, explore, or use `/shop`.", ephemeral=True)

        lines = []
        equipped = {}
        for item_id, eq_slot, name, slot, rank, stats_json in rows:
            mark = "✅" if eq_slot else "—"
            if eq_slot:
                equipped[slot] = name
            stats = json.loads(stats_json or "{}")
            s = ", ".join(f"{k}+{v}" for k, v in stats.items())
            lines.append(f"`{item_id}` • **{name}** ({rank} {slot}) [{mark}]  *{s or '—'}*")

        if not lines:
            lines = ["No Memories held."]

        eq_lines = [f"**{slot.title()}:** {equipped.get(slot, '—')}" for slot in ("weapon","armor","trinket")]
        desc = "**Equipped**\n" + "\n".join(eq_lines) + "\n\n**Backpack**\n" + "\n".join(lines)
        emb = discord.Embed(title="Inventory", description=desc, color=discord.Colour.dark_teal())
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @app_commands.command(name="equip", description="Equip a Memory by its item id.")
    @app_commands.describe(item_id="The ID of the item to equip")
    async def equip(self, interaction: Interaction, item_id: int):
        user_id = str(interaction.user.id)
        async with get_db() as db:
            row = await (await db.execute(
                "SELECT m.slot FROM inventory i JOIN memories m ON i.item_id=m.item_id WHERE i.user_id=? AND i.item_id=?",
                (user_id, item_id)
            )).fetchone()
            if not row:
                return await interaction.response.send_message("You don't own that item.", ephemeral=True)
            slot = row[0]

            # Unequip any currently equipped in this slot
            await db.execute("UPDATE inventory SET equipped_slot=NULL WHERE user_id=? AND equipped_slot=?", (user_id, slot))
            # Equip the new one
            await db.execute("UPDATE inventory SET equipped_slot=? WHERE user_id=? AND item_id=?", (slot, user_id, item_id))
            await db.commit()
        await interaction.response.send_message(f"Equipped `{item_id}` in **{slot}** slot.", ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(Inventory(bot))
