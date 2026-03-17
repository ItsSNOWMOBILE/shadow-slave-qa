import json, pathlib
import discord
from discord.ext import commands
from discord import Interaction, app_commands
from cogs.game.db.db import get_db

class Shop(commands.Cog):
    def __init__(self, bot): self.bot = bot

    # Group for shop commands
    shop_group = app_commands.Group(name="shop", description="Browse and buy Memories from Sunny's Emporium.")

    @shop_group.command(name="list", description="Browse Memories for sale.")
    @app_commands.describe(rank_filter="Filter items by rank")
    @app_commands.choices(rank_filter=[
        app_commands.Choice(name="Any", value="Any"),
        app_commands.Choice(name="Awakened", value="Awakened"),
        app_commands.Choice(name="Fallen", value="Fallen")
    ])
    async def shop_list(self, interaction: Interaction, rank_filter: app_commands.Choice[str] = None):
        # Default to "Any" if not provided
        filter_val = rank_filter.value if rank_filter else "Any"
        
        async with get_db() as db:
            if filter_val == "Any":
                cur = await db.execute("SELECT item_id, name, rank, slot, price FROM memories ORDER BY price ASC LIMIT 20")
            else:
                cur = await db.execute("SELECT item_id, name, rank, slot, price FROM memories WHERE rank=? ORDER BY price ASC LIMIT 20", (filter_val,))
            rows = await cur.fetchall()

        if not rows:
            return await interaction.response.send_message("Shop is empty.", ephemeral=True)

        emb = discord.Embed(title="Sunny’s Brilliant Emporium", color=discord.Colour.gold())
        for item_id, name, rank, slot, price in rows:
            emb.add_field(name=f"{name} — {rank} {slot}", value=f"`{item_id}` • Price: **{price}** shards", inline=False)
        emb.set_footer(text="Use /shop buy <item_id>")
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @shop_group.command(name="buy", description="Buy a Memory by item id.")
    @app_commands.describe(item_id="The ID of the item to purchase")
    async def shop_buy(self, interaction: Interaction, item_id: int):
        user_id = str(interaction.user.id)
        async with get_db() as db:
            row = await (await db.execute("SELECT price FROM memories WHERE item_id=?", (item_id,))).fetchone()
            if not row:
                return await interaction.response.send_message("Item not found.", ephemeral=True)
            price = row[0]
            # user shards
            urow = await (await db.execute("SELECT shards FROM users WHERE user_id=?", (user_id,))).fetchone()
            if not urow:
                await db.execute("INSERT INTO users(user_id) VALUES (?)", (user_id,))
                await db.commit()
                return await interaction.response.send_message("Profile created. Try again.", ephemeral=True)
            shards = urow[0]
            if shards < price:
                return await interaction.response.send_message("Not enough shards.", ephemeral=True)

            await db.execute("UPDATE users SET shards=shards-? WHERE user_id=?", (price, user_id))
            # add/increment inventory
            exists = await (await db.execute("SELECT qty FROM inventory WHERE user_id=? AND item_id=?", (user_id, item_id))).fetchone()
            if exists:
                await db.execute("UPDATE inventory SET qty=qty+1 WHERE user_id=? AND item_id=?", (user_id, item_id))
            else:
                await db.execute("INSERT INTO inventory(user_id, item_id, equipped_slot, qty) VALUES (?, ?, NULL, 1)", (user_id, item_id))
            await db.commit()

        await interaction.response.send_message(f"Purchased `{item_id}` successfully.", ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(Shop(bot))
