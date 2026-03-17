# cogs/game/combat/pvp.py

import asyncio
import random
from typing import Tuple, Dict, Set

import discord
from discord.ext import commands
from discord import Interaction, ui, ButtonStyle, app_commands

from cogs.game.core._stats import compute_player_stats

# Track active duels by pair to prevent double-starts / spam
# Key is an ordered tuple (lower_id, higher_id)
ACTIVE_DUELS: Set[Tuple[str, str]] = set()


def duel_key(a: str, b: str) -> Tuple[str, str]:
    return (a, b) if a < b else (b, a)


class DuelInvite(discord.ui.View):
    """
    Invite view with a single 'Accept' button.
    - Locks and disables on first valid click to stop double-accept.
    - On timeout, clears ACTIVE_DUELS entry.
    """
    def __init__(self, bot: commands.Bot, challenger_id: int, target_id: int):
        super().__init__(timeout=60)
        self.bot = bot
        self.challenger_id = str(challenger_id)
        self.target_id = str(target_id)
        self._lock = asyncio.Lock()
        self._handled = False  # True once we start the duel

    async def on_timeout(self) -> None:
        # If nobody accepted in time, release the pair key if we reserved it
        ACTIVE_DUELS.discard(duel_key(self.challenger_id, self.target_id))

    def _disable_all(self):
        for c in self.children:
            if hasattr(c, 'disabled'):
                c.disabled = True

    @discord.ui.button(label="Accept Duel", style=discord.ButtonStyle.danger)
    async def accept(self, interaction: Interaction, btn: discord.ui.Button):
        async with self._lock:
            # Only the invited target can accept
            if str(interaction.user.id) != self.target_id:
                return await interaction.response.send_message("Not for you.", ephemeral=True)

            if self._handled:
                return await interaction.response.send_message("Duel is already starting…", ephemeral=True)

            # Mark handled & disable UI first to stop double clicks during I/O
            self._handled = True
            self._disable_all()
            try:
                if interaction.response.is_done():
                    await interaction.edit_original_response(content="Duel accepted. Preparing arena…", view=self)
                else:
                    await interaction.response.edit_message(content="Duel accepted. Preparing arena…", view=self)
            except Exception:
                pass

            # Start duel (release the view from the message)
            try:
                await start_duel(interaction, self.challenger_id, self.target_id)
            finally:
                # No matter what, clear the active pair
                ACTIVE_DUELS.discard(duel_key(self.challenger_id, self.target_id))


async def start_duel(interaction: Interaction, pid_a: str, pid_b: str):
    """
    Very simple sequential duel simulation.
    Uses a pair key to prevent concurrent duplicates.
    """
    key = duel_key(pid_a, pid_b)
    if key in ACTIVE_DUELS:
        # This is extremely unlikely to trigger given the invite-level lock,
        # but it's a belt-and-suspenders check.
        return await interaction.followup.send("A duel between you two is already in progress.", ephemeral=True)
    ACTIVE_DUELS.add(key)

    try:
        stats_a = await compute_player_stats(pid_a)
        stats_b = await compute_player_stats(pid_b)
        hp_a, hp_b = stats_a["hp"], stats_b["hp"]
        turn = random.choice(["A", "B"])
        log = [f"**Duel begins!** ({'A' if turn=='A' else 'B'} goes first)"]

        def swing(stats):
            lo, hi = stats["atk_min"], stats["atk_max"]
            dmg = random.randint(lo, hi)
            if random.random() < stats["crit_pct"]:
                dmg = int(dmg * 1.75)
            return dmg

        # Simple back-and-forth with a safety cap
        for _ in range(30):
            if turn == "A":
                dmg = max(1, swing(stats_a))
                hp_b = max(0, hp_b - dmg)
                log.append(f"A hits B for **{dmg}** (`{hp_b}` HP left)")
                turn = "B"
            else:
                dmg = max(1, swing(stats_b))
                hp_a = max(0, hp_a - dmg)
                log.append(f"B hits A for **{dmg}** (`{hp_a}` HP left)")
                turn = "A"
            if hp_a <= 0 or hp_b <= 0:
                break

        if hp_a > hp_b:
            res = "**A wins!**"
        elif hp_b > hp_a:
            res = "**B wins!**"
        else:
            res = "**Draw!**"

        # Mentions for nice output
        guild = interaction.guild
        ma = guild.get_member(int(pid_a)) if guild else None
        mb = guild.get_member(int(pid_b)) if guild else None
        name_a = ma.mention if ma else f"<@{pid_a}>"
        name_b = mb.mention if mb else f"<@{pid_b}>"

        # Trim log if too long
        body = "\n".join(log[:20])
        text = f"{name_a} vs {name_b}\n{body}\n\n{res}"
        await interaction.followup.send(text)
    finally:
        ACTIVE_DUELS.discard(key)


class PVP(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="duel", description="Challenge someone to a Dreamscape duel.")
    async def duel(self, interaction: Interaction, target: discord.Member):
        # sanity checks
        if target.bot or target.id == interaction.user.id:
            return await interaction.response.send_message("Pick a real opponent.", ephemeral=True)

        a = str(interaction.user.id)
        b = str(target.id)
        key = duel_key(a, b)

        # Avoid multiple invites that could race into double starts
        if key in ACTIVE_DUELS:
            return await interaction.response.send_message("You two already have a duel pending or in progress.", ephemeral=True)

        # Reserve the pair immediately; freed on accept/timeout
        ACTIVE_DUELS.add(key)

        view = DuelInvite(self.bot, interaction.user.id, target.id)
        await interaction.response.send_message(
            f"{target.mention}, **{interaction.user.display_name}** challenges you!",
            view=view
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(PVP(bot))
