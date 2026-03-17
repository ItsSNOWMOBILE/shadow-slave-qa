# cogs/game/core/progression.py
import io
import json
import discord
from discord.ext import commands
from discord import Interaction, app_commands, ui
from importlib.resources import files as pkg_files

from cogs.game.db.db import get_db
from cogs.game.data.balance import next_threshold, BASE_PLAYER_HP
from cogs.game.ui._status_card import build_profile_card
from cogs.game.ui.embeds import profile_embed  # keep for small metadata if you want

ASPECTS_PATH = pkg_files("cogs.game.data.content") / "aspects.json"
with open(ASPECTS_PATH, "r", encoding="utf-8") as f:
    ASPECTS_DATA = json.load(f)
REROLL_ITEM_ID = None

async def ensure_profile(uid: str):
    async with get_db() as db:
        await db.execute(
            "INSERT INTO users (user_id) VALUES (?) ON CONFLICT(user_id) DO NOTHING",
            (uid,),
        )
        await db.commit()

async def pick_state(uid: str):
    """Returns (rank, aspect_name, reroll_qty)."""
    async with get_db() as db:
        urow = await (await db.execute(
            "SELECT rank, aspect_name FROM users WHERE user_id=?", (uid,)
        )).fetchone()
        if not urow:
            return "Sleeper", None, 0
        rank, aspect = urow
        qty = 0
        if REROLL_ITEM_ID is not None and aspect:
            r = await (await db.execute(
                "SELECT qty FROM inventory WHERE user_id=? AND item_id=?",
                (uid, REROLL_ITEM_ID),
            )).fetchone()
            qty = (r[0] if r else 0)
        return rank, aspect, qty

class AspectPicker(discord.ui.View):
    def __init__(self, user_id: int, spend_reroll: bool):
        super().__init__(timeout=120)
        self.user_id = str(user_id)
        self.spend_reroll = spend_reroll
        sel = discord.ui.Select(
            placeholder="Choose your Aspect",
            options=[discord.SelectOption(label=a["name"], description=a["ability_name"])
                     for a in ASPECTS_DATA],
            min_values=1, max_values=1
        )
        sel.callback = self.on_select
        self.add_item(sel)

    async def on_select(self, interaction: Interaction):
        if str(interaction.user.id) != self.user_id:
            return await interaction.response.send_message("Not your picker.", ephemeral=True)
        choice = interaction.data["values"][0]
        data = next(a for a in ASPECTS_DATA if a["name"] == choice)

        async with get_db() as db:
            # spend reroll if applicable
            if self.spend_reroll and REROLL_ITEM_ID is not None:
                await db.execute(
                    "UPDATE inventory SET qty=qty-1 WHERE user_id=? AND item_id=? AND qty>0",
                    (self.user_id, REROLL_ITEM_ID),
                )
            # upsert aspect
            await db.execute(
                """INSERT INTO aspects(user_id, name, ability_name, innate_name, attribute_name, flaw_name, params_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                     name=excluded.name, ability_name=excluded.ability_name, innate_name=excluded.innate_name,
                     attribute_name=excluded.attribute_name, flaw_name=excluded.flaw_name, params_json=excluded.params_json""",
                (self.user_id, data["name"], data["ability_name"], data["innate_name"],
                 data["attribute_name"], data["flaw_name"], json.dumps(data.get("params", {})))
            )
            await db.execute("UPDATE users SET aspect_name=? WHERE user_id=?", (data["name"], self.user_id))
            await db.commit()

        for c in self.children:
             if hasattr(c, 'disabled'): # Safety check
                c.disabled = True
        await interaction.response.edit_message(content=f"Aspect chosen: **{choice}**", view=self)


class Progression(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="start", description="Begin (or reroll if eligible) your Aspect.")
    async def start(self, interaction: Interaction):
        uid = str(interaction.user.id)
        await ensure_profile(uid)
        rank, aspect, rerolls = await pick_state(uid)

        # First-time pick: Sleeper only (tweak if you like)
        if not aspect:
            if rank != "Sleeper":
                return await interaction.response.send_message(
                    "Only **Sleepers** can choose their first Aspect.", ephemeral=True
                )
            return await interaction.response.send_message(
                "Choose your **Aspect**:", view=AspectPicker(interaction.user.id, spend_reroll=False), ephemeral=True
            )

        # Already has an aspect — allow reroll if the player has a sigil
        if REROLL_ITEM_ID is not None and rerolls > 0:
            return await interaction.response.send_message(
                f"You have a **Reroll Sigil** (`x{rerolls}`). Choose a new **Aspect**:",
                view=AspectPicker(interaction.user.id, spend_reroll=True), ephemeral=True
            )

        return await interaction.response.send_message(
            "You have already chosen an Aspect (no reroll available).", ephemeral=True
        )

    @app_commands.command(name="profile", description="View your Spell profile.")
    async def profile(self, interaction: Interaction):
        user_id = str(interaction.user.id)
        # ensure user row
        async with get_db() as db:
            row = await (await db.execute(
                "SELECT rank, location, shards, core_progress, aspect_name FROM users WHERE user_id=?",
                (user_id,)
            )).fetchone()
            if not row:
                await db.execute("INSERT INTO users(user_id) VALUES (?)", (user_id,))
                await db.commit()
                row = ("Sleeper", "NQSC", 0, 0, None)

        rank, location, shards, core, aspect_name = row
        core_cap = next_threshold(rank)

        # Build image (rank-themed)
        avatar_bytes = None
        try:
            avatar_bytes = await interaction.user.display_avatar.read()
        except Exception:
            pass

        png = build_profile_card(
            user_name=interaction.user.display_name,
            rank=rank,
            aspect=aspect_name,
            shards=int(shards or 0),
            core_progress=int(core or 0),
            core_cap=int(core_cap or 100),
            avatar_bytes=avatar_bytes,
        )

        file = discord.File(io.BytesIO(png), filename="profile.png")
        emb = discord.Embed(
            title="",
            description=f"Location: **{location}**",
            color=discord.Colour.blue()
        )
        emb.set_image(url="attachment://profile.png")

        await interaction.response.send_message(embed=emb, file=file, ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(Progression(bot))
