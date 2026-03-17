# cogs/game/world/forgotten_shore_explore.py
import random
from typing import Optional

import discord
from discord.ext import commands
from discord import Interaction, app_commands

from cogs.game.db.db import get_db
from cogs.game.ui._spell import s

# Skyborne gives +glide → safer cliff routes + bonus cache chance
GLIDE_BASE_SAFE = 0.55    # base success chance for cliff routes (no Skyborne)
GLIDE_SKYBORNE_BONUS = 0.30
CACHE_BASE_CHANCE = 0.15  # find a cache on success
CACHE_SKY_BONUS = 0.10

# Cache rewards
CACHE_SHARDS = (20, 50)
CACHE_MEMORY_RANK = "Awakened"
CACHE_MEMORY_CHANCE = 0.18

class FSExplore(commands.Cog):
    """Forgotten Shore exploration — routes with Skyborne bonuses."""
    def __init__(self, bot): self.bot = bot

    async def _has_skyborne(self, user_id: str) -> bool:
        async with get_db() as db:
            row = await (await db.execute("SELECT params_json FROM aspects WHERE user_id=?", (user_id,))).fetchone()
        if not row or not row[0]:
            return False
        return "Skyborne" in (await self._aspect_name(user_id))

    async def _aspect_name(self, user_id: str) -> Optional[str]:
        async with get_db() as db:
            row = await (await db.execute("SELECT name FROM aspects WHERE user_id=?", (user_id,))).fetchone()
        return row[0] if row else None

    fs_group = app_commands.Group(name="fs", description="Explore the Forgotten Shore: list routes and venture along a chosen path.")

    @fs_group.command(name="info", description="Info about FS routes.")
    async def fs_info(self, interaction: Interaction):
        emb = discord.Embed(
            title="Forgotten Shore — Exploration",
            description=(
                "`/fs routes` — Show available exploration routes\n"
                "`/fs explore <route>` — Explore using a chosen route"
            ),
            color=discord.Colour.blurple()
        )
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @fs_group.command(name="routes", description="Show Forgotten Shore exploration routes.")
    async def fs_routes(self, interaction: Interaction):
        lines = [
            "**Cliff Glide (risky, fast)** — Shortcut over jagged cliffs.",
            "**Coral Labyrinth (safe, slow)** — Weave through coral channels.",
            "**Shoreline March (balanced)** — Hug the surf; watch for scavengers.",
        ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @fs_group.command(name="explore", description="Explore Forgotten Shore. Pick a route.")
    @app_commands.describe(route="Choose a route")
    @app_commands.choices(route=[
        app_commands.Choice(name="Cliff Glide", value="cliff"),
        app_commands.Choice(name="Coral Labyrinth", value="labyrinth"),
        app_commands.Choice(name="Shoreline March", value="shore")
    ])
    async def fs_explore(self, interaction: Interaction, route: app_commands.Choice[str]):
        user_id = str(interaction.user.id)
        sky = await self._has_skyborne(user_id)
        route_val = route.value

        # success chances
        if route_val == "cliff":
            base = GLIDE_BASE_SAFE + (GLIDE_SKYBORNE_BONUS if sky else 0.0)
            success = random.random() < base
            detail = "leap from ledge to ledge" if sky else "scramble across crumbling rock"
        elif route_val == "labyrinth":
            base = 0.85
            success = random.random() < base
            detail = "thread narrow coral halls"
        else:
            base = 0.70
            success = random.random() < base
            detail = "trace the surf and dodge wrecks"

        # resolve
        if not success:
            # minor failure → small shard loss (fatigue) and optional HP chip (you can expand later)
            loss = random.randint(8, 16)
            async with get_db() as db:
                await db.execute("UPDATE users SET shards=MAX(shards-?,0) WHERE user_id=?", (loss, user_id))
                await db.commit()
            return await interaction.response.send_message(
                s(f"You {detail} but falter. You drop {loss} shards on the rocks."),
                ephemeral=True
            )

        # success → shards + chance at cache
        shard_gain = random.randint(18, 35)
        async with get_db() as db:
            await db.execute("UPDATE users SET shards=shards+? WHERE user_id=?", (shard_gain, user_id))
            await db.commit()

        cache_chance = CACHE_BASE_CHANCE + (CACHE_SKY_BONUS if (route_val=="cliff" and sky) else 0.0)
        cache_txt = ""
        if random.random() < cache_chance:
            bonus = random.randint(*CACHE_SHARDS)
            mem_txt = ""
            async with get_db() as db:
                await db.execute("UPDATE users SET shards=shards+? WHERE user_id=?", (bonus, user_id))
                # memory roll
                if random.random() < CACHE_MEMORY_CHANCE:
                    cur = await db.execute("SELECT item_id, name FROM memories WHERE rank=? ORDER BY RANDOM() LIMIT 1", (CACHE_MEMORY_RANK,))
                    row = await cur.fetchone()
                    if row:
                        item_id, name = row
                        have = await (await db.execute("SELECT qty FROM inventory WHERE user_id=? AND item_id=?", (user_id, item_id))).fetchone()
                        if have:
                            await db.execute("UPDATE inventory SET qty=qty+1 WHERE user_id=? AND item_id=?", (user_id, item_id))
                        else:
                            await db.execute("INSERT INTO inventory(user_id, item_id, equipped_slot, qty) VALUES (?, ?, NULL, 1)", (user_id, item_id))
                        mem_txt = f"\n**[You have obtained {name}.]**"
                await db.commit()
            cache_txt = f"\n**[You discover a hidden cache (+{bonus} shards).]**" + mem_txt

        sky_txt = " (your wings steady you)" if (route_val=="cliff" and sky) else ""
        await interaction.response.send_message(
            f"**[Path cleared.]** You {detail}{sky_txt}. **[You have gained {shard_gain} shards.]**{cache_txt}",
            ephemeral=True
        )

async def setup(bot: commands.Bot):
    await bot.add_cog(FSExplore(bot))
