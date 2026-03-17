import random, time
import discord
from discord.ext import commands
from discord import Interaction, app_commands
from cogs.game.db.db import get_db
from cogs.game.core._stats import compute_player_stats

K_FACTOR = 32

def expected_score(ra, rb):
    return 1.0 / (1 + 10 ** ((rb - ra)/400))

async def ensure_ladder_row(user_id: str):
    async with get_db() as db:
        await db.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (user_id,))
        await db.execute("INSERT OR IGNORE INTO ladder(user_id) VALUES (?)", (user_id,))
        await db.commit()

async def apply_elo(winner_id: str, loser_id: str):
    async with get_db() as db:
        wa = await (await db.execute("SELECT elo FROM ladder WHERE user_id=?", (winner_id,))).fetchone()
        la = await (await db.execute("SELECT elo FROM ladder WHERE user_id=?", (loser_id,))).fetchone()
        ra = wa[0] if wa else 1000
        rb = la[0] if la else 1000
        ea = expected_score(ra, rb)
        eb = expected_score(rb, ra)
        ra_new = round(ra + K_FACTOR * (1 - ea))
        rb_new = round(rb + K_FACTOR * (0 - eb))
        now = int(time.time())
        await db.execute("UPDATE ladder SET elo=?, wins=wins+1, last_play_ts=? WHERE user_id=?", (ra_new, now, winner_id))
        await db.execute("UPDATE ladder SET elo=?, losses=losses+1, last_play_ts=? WHERE user_id=?", (rb_new, now, loser_id))
        await db.commit()
        return ra_new, rb_new

class Dreamscape(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.queue: list[str] = []  # user_id strings

    # Group for dreamscape commands
    dream_group = app_commands.Group(name="dream", description="Ranked Dreamscape duels: queue, leave, and view the ladder.")

    @dream_group.command(name="info", description="View info about Dreamscape ranked duels.")
    async def dream_info(self, interaction: Interaction):
        emb = discord.Embed(
            title="Dreamscape",
            description=(
                "`/dream queue` — Enter the ranked 1v1 queue\n"
                "`/dream leave` — Leave the queue\n"
                "`/dream ladder` — View top 10 ladder"
            ),
            color=discord.Colour.teal()
        )
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @dream_group.command(name="queue", description="Enter the Dreamscape ranked 1v1 queue.")
    async def dream_queue(self, interaction: Interaction):
        uid = str(interaction.user.id)
        if uid in self.queue:
            return await interaction.response.send_message("You are already queued.", ephemeral=True)
        await ensure_ladder_row(uid)
        self.queue.append(uid)
        await interaction.response.send_message("Queued for ranked 1v1. You’ll be matched automatically.", ephemeral=True)

        # attempt match
        if len(self.queue) >= 2:
            a = self.queue.pop(0)
            b = self.queue.pop(0)
            await self.start_match(interaction, a, b)

    @dream_group.command(name="leave", description="Leave the Dreamscape queue.")
    async def dream_leave(self, interaction: Interaction):
        uid = str(interaction.user.id)
        if uid in self.queue:
            self.queue.remove(uid)
            return await interaction.response.send_message("You left the queue.", ephemeral=True)
        await interaction.response.send_message("You are not queued.", ephemeral=True)

    async def start_match(self, interaction: Interaction, a_id: str, b_id: str):
        # Simple best-of-30 swing duel (safe, no shard loss)
        guild = interaction.guild
        pa = guild.get_member(int(a_id))
        pb = guild.get_member(int(b_id))
        name_a = pa.mention if pa else f"<@{a_id}>"
        name_b = pb.mention if pb else f"<@{b_id}>"

        sa = await compute_player_stats(a_id)
        sb = await compute_player_stats(b_id)
        hp_a, hp_b = sa["hp"], sb["hp"]
        turn = random.choice(["A","B"])
        log = [f"**Dreamscape Duel** {name_a} vs {name_b} — ({'A' if turn=='A' else 'B'} starts)"]

        def swing(s):
            lo, hi = s["atk_min"], s["atk_max"]
            dmg = random.randint(lo, hi)
            if random.random() < s["crit_pct"]:
                dmg = int(dmg * 1.75)
            return max(1, dmg)

        for _ in range(30):
            if turn == "A":
                dmg = max(1, swing(sa) - sb["armor"])
                hp_b = max(0, hp_b - dmg)
                log.append(f"A strikes for **{dmg}** (`{hp_b}` left)")
                turn = "B"
            else:
                dmg = max(1, swing(sb) - sa["armor"])
                hp_a = max(0, hp_a - dmg)
                log.append(f"B strikes for **{dmg}** (`{hp_a}` left)")
                turn = "A"
            if hp_a <= 0 or hp_b <= 0:
                break

        if hp_a > hp_b: winner, loser = a_id, b_id
        elif hp_b > hp_a: winner, loser = b_id, a_id
        else: winner = loser = None

        msg_content = ""
        if winner and loser:
            await ensure_ladder_row(winner); await ensure_ladder_row(loser)
            new_w, new_l = await apply_elo(winner, loser)
            win_name = guild.get_member(int(winner))
            msg = "\n".join(log[:20]) + f"\n\n**Winner:** {win_name.mention if win_name else winner}  *(ELO updated)*"
            msg_content = f"{win_name.mention if win_name else winner} won against {guild.get_member(int(loser)).mention if guild.get_member(int(loser)) else loser}"
        else:
            msg = "\n".join(log[:20]) + "\n\n**Result:** Draw."
            msg_content = "Duel ended in a draw."

        emb = discord.Embed(title="Dreamscape Result", description=msg, color=discord.Colour.teal())
        
        # Use followup if available (needs logic to find valid interaction, or just send to channel)
        try:
           if interaction.response.is_done():
              await interaction.followup.send(content=msg_content, embed=emb)
           else:
               # If match started instantly from queue command
               await interaction.followup.send(content=msg_content, embed=emb)
        except Exception:
             # If we can't reply to original interaction (e.g. from queue), we might need another way
             # For now assume mostly works or we just lose the output in edge cases
             if interaction.channel:
                 await interaction.channel.send(content=msg_content, embed=emb)

    @dream_group.command(name="ladder", description="View Dreamscape ladder top 10.")
    async def ladder(self, interaction: Interaction):
        async with get_db() as db:
            cur = await db.execute("SELECT user_id, elo, wins, losses FROM ladder ORDER BY elo DESC LIMIT 10")
            rows = await cur.fetchall()
        if not rows:
            return await interaction.response.send_message("No ladder data yet. Queue with `/dream queue`.", ephemeral=True)
        lines = []
        for i, (uid, elo, w, l) in enumerate(rows, start=1):
            m = interaction.guild.get_member(int(uid)) if interaction.guild else None
            lines.append(f"**{i}.** {m.mention if m else f'<@{uid}>'} — **{elo}** ELO  *(W{w}/L{l})*")
        emb = discord.Embed(title="Dreamscape Ladder — Top 10", description="\n".join(lines), color=discord.Colour.teal())
        await interaction.response.send_message(embed=emb)

async def setup(bot: commands.Bot):
    await bot.add_cog(Dreamscape(bot))
