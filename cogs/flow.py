import discord
from discord.ext import commands, tasks
from discord import app_commands, Interaction, ButtonStyle
from discord.ui import View, Button, Modal, TextInput
import time
from collections import deque
import logging
from typing import List, Tuple, Dict
import aiosqlite
from core.config import config
from helpers import is_sstaff

# Setup Logger
logger = logging.getLogger(__name__)

# Constants
TARGET_CHANNEL_ID = 982239191092043816
DB_PATH = "data/flow.db"

# Default Thresholds (Score -> Slowmode)
# Floor is 5s
DEFAULT_THRESHOLDS: List[Tuple[int, int]] = [
    (60, 30),
    (30, 15),
    (25, 12),
    (20, 10),
    (15, 8),
    (0, 5)   # Minimum 5s
]

STATUS_EMOJI = {
    5: "🟢",
    8: "🟢",
    10: "🟡",
    12: "🟡",
    15: "🟠",
    30: "🔴",
    60: "🔥"
}

# ────────────────────────────────────────────────────────────────────────────────
# UI Components
# ────────────────────────────────────────────────────────────────────────────────

class FlowStatusView(View):
    def __init__(self, cog):
        super().__init__(timeout=180)
        self.cog = cog

    async def update_embed(self, interaction: Interaction):
        embed = self.build_embed()
        await interaction.response.edit_message(embed=embed, view=self)

    def build_embed(self) -> discord.Embed:
        # Get raw stats
        mpm, users = self.cog.get_stats()
        
        # Calculate Current Score (hypothetical, based on current slowmode)
        channel = self.cog.bot.get_channel(TARGET_CHANNEL_ID)
        current_sm = channel.slowmode_delay if channel else 0
        
        # Calculate what the score IS right now given network conditions
        score = self.cog.calculate_score(mpm, users, current_sm)
        
        emoji = STATUS_EMOJI.get(current_sm, "⚪")
        if isinstance(current_sm, int) and current_sm not in STATUS_EMOJI and current_sm > 5:
             emoji = "⚪"
        elif current_sm <= 5: 
             emoji = "🟢"
        
        status_text = "🟢 **Enabled**" if self.cog.enabled else "🔴 **Disabled**"

        desc = (
            f"**Status:** {status_text}\n"
            f"**Target Channel:** <#{TARGET_CHANNEL_ID}>\n"
            f"**Flow Score:** `{int(score)}`\n"
            f"**Raw MPM:** `{mpm}` | **Active Users:** `{users}`\n"
            f"**Current Slowmode:** `{current_sm}s` {emoji}\n\n"
            "**Active Thresholds (Score -> Slowmode)**\n"
        )
        
        sorted_thresholds = sorted(self.cog.thresholds, key=lambda x: x[0], reverse=True)
        for s, sm in sorted_thresholds:
            desc += f"• **> {s}** Score ➔ **{sm}s**\n"
            
        desc += "\n```Score = (MPM * Scale) + (Users * 2)```"

        embed = discord.Embed(
            title="Flow Monitor Control Panel",
            description=desc,
            color=discord.Color.blue(),
            timestamp=discord.utils.utcnow()
        )
        return embed

    @discord.ui.button(label="Refresh", style=ButtonStyle.secondary, emoji="🔄")
    async def refresh_btn(self, interaction: Interaction, button: Button):
        await self.update_embed(interaction)

    @discord.ui.button(label="Add Threshold", style=ButtonStyle.success, emoji="➕")
    async def add_btn(self, interaction: Interaction, button: Button):
        await interaction.response.send_modal(AddThresholdModal(self.cog, self))

    @discord.ui.button(label="Remove Threshold", style=ButtonStyle.danger, emoji="➖")
    async def remove_btn(self, interaction: Interaction, button: Button):
        await interaction.response.send_modal(RemoveThresholdModal(self.cog, self))

    @discord.ui.button(label="Toggle Monitor", style=ButtonStyle.primary, emoji="⏯️")
    async def toggle_btn(self, interaction: Interaction, button: Button):
        self.cog.enabled = not self.cog.enabled
        await self.update_embed(interaction)

class AddThresholdModal(Modal):
    def __init__(self, cog, view):
        super().__init__(title="Add Flow Threshold")
        self.cog = cog
        self.parent_view = view
        
        self.score_input = TextInput(label="Flow Score Trigger", placeholder="e.g. 100", required=True)
        self.slowmode_input = TextInput(label="Slowmode (Seconds)", placeholder="e.g. 10", required=True)
        
        self.add_item(self.score_input)
        self.add_item(self.slowmode_input)

    async def on_submit(self, interaction: Interaction):
        try:
            score = int(self.score_input.value)
            slowmode = int(self.slowmode_input.value)
            
            if score < 0 or slowmode < 0:
                 return await interaction.response.send_message("Values must be positive.", ephemeral=True)
            
            await self.cog.db.execute('INSERT OR REPLACE INTO thresholds (rate, slowmode) VALUES (?, ?)', (score, slowmode))
            await self.cog.db.commit()
            await self.cog._refresh_thresholds()
            
            embed = self.parent_view.build_embed()
            await interaction.response.edit_message(embed=embed, view=self.parent_view)
            
        except ValueError:
            await interaction.response.send_message("Please enter valid integers.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

class RemoveThresholdModal(Modal):
    def __init__(self, cog, view):
        super().__init__(title="Remove Flow Threshold")
        self.cog = cog
        self.parent_view = view
        
        self.score_input = TextInput(label="Score to Remove", placeholder="e.g. 100", required=True)
        self.add_item(self.score_input)

    async def on_submit(self, interaction: Interaction):
        try:
            score = int(self.score_input.value)
            
            exists = any(t[0] == score for t in self.cog.thresholds)
            if not exists:
                return await interaction.response.send_message(f"No threshold found for score {score}.", ephemeral=True)

            await self.cog.db.execute('DELETE FROM thresholds WHERE rate = ?', (score,))
            await self.cog.db.commit()
            await self.cog._refresh_thresholds()
            
            embed = self.parent_view.build_embed()
            await interaction.response.edit_message(embed=embed, view=self.parent_view)
            
        except ValueError:
            await interaction.response.send_message("Please enter a valid integer score.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

# ────────────────────────────────────────────────────────────────────────────────
# Main Cog
# ────────────────────────────────────────────────────────────────────────────────

class FlowCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        # Deque stores tuples: (timestamp, user_id)
        self.message_data = deque()
        self.current_slowmode = 5  # Default known
        self.cooldown_until = 0
        self.last_update = 0
        self.db = None
        self.thresholds: List[Tuple[int, int]] = []
        self.enabled = True
        self.clean_data.start()

    async def cog_load(self):
        try:
            self.db = await aiosqlite.connect(DB_PATH)
            await self.db.execute('CREATE TABLE IF NOT EXISTS thresholds (rate INTEGER PRIMARY KEY, slowmode INTEGER)')
            await self.db.commit()
            await self._refresh_thresholds()
            logger.info("FlowCog: Database connected.")
        except Exception as e:
            logger.error(f"FlowCog: Init Error {e}")

    async def cog_unload(self):
        self.clean_data.cancel()
        if self.db: await self.db.close()

    async def _refresh_thresholds(self):
        if not self.db: return
        async with self.db.execute('SELECT rate, slowmode FROM thresholds ORDER BY rate DESC') as cursor:
            rows = await cursor.fetchall()
            if not rows:
                await self.db.executemany('INSERT OR IGNORE INTO thresholds (rate, slowmode) VALUES (?, ?)', DEFAULT_THRESHOLDS)
                await self.db.commit()
                self.thresholds = sorted(DEFAULT_THRESHOLDS, key=lambda x: x[0], reverse=True)
            else:
                self.thresholds = sorted(rows, key=lambda x: x[0], reverse=True)

    @tasks.loop(seconds=5)
    async def clean_data(self):
        now = time.time()
        # Remove old measure points > 60s
        while self.message_data and now - self.message_data[0][0] > 60:
            self.message_data.popleft()
        await self.adjust_slowmode()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.channel.id != TARGET_CHANNEL_ID or message.author.bot: return
        
        # Check for bypass permission (Manage Messages usually implies Mod/Admin)
        # We weight them less so they don't trigger slowmode as easily
        weight = 0.25 if message.author.guild_permissions.manage_messages else 1.0
        
        self.message_data.append((time.time(), message.author.id, weight))
        await self.adjust_slowmode()

    def get_stats(self) -> Tuple[float, int]:
        """Returns (Weighted MPM, UniqueUsers) for last 60s"""
        now = time.time()
        count = 0.0
        users = set()
        
        # Iterate backwards
        for item in reversed(self.message_data):
            if len(item) == 3:
                ts, uid, weight = item
            else:
                # Fallback for old data structure if hot-reloaded without full restart
                ts, uid = item
                weight = 1.0
                
            if now - ts <= 60:
                count += weight
                users.add(uid)
            else:
                break
        return count, len(users)

    def calculate_score(self, mpm: float, users: int, current_slowmode: int) -> float:
        """
        Flow Score = (MPM * Scale) + (Users * Bonus)
        Scale increases with slowmode to estimate 'suppressed' traffic
        """
        # Base scale is 1.0 (no slowmode)
        # At 30s slowmode, measured MPM is naturally lower, so we scale it up
        # Heuristic: 1 + (Slowmode / 15)
        # 0s -> 1.0x
        # 5s -> 1.33x
        # 15s -> 2.0x
        # 30s -> 3.0x
        scale = 1 + (current_slowmode / 15.0)
        
        user_bonus = users * 2.0 # Each user adds 2 points to score
        
        score = (mpm * scale) + user_bonus
        return score

    async def adjust_slowmode(self):
        if not self.enabled: return

        channel = self.bot.get_channel(TARGET_CHANNEL_ID)
        if not channel: return

        # Get current state
        current_actual = channel.slowmode_delay
        
        # Calculate Stats
        mpm, users = self.get_stats()
        score = self.calculate_score(mpm, users, current_actual)
        
        # Find Target
        target_slowmode = 5 # Absolute Floor
        
        for threshold_score, slowmode_seconds in self.thresholds:
            if score >= threshold_score:
                target_slowmode = slowmode_seconds
                break
        # Ensure we never go below 5
        if target_slowmode < 5: target_slowmode = 5

        # Hysteresis Logic
        now = time.time()
        
        # Rate Limit Protection: Don't edit more than once every 5 seconds
        if hasattr(self, 'last_update') and now - self.last_update < 5:
            return

        if target_slowmode == current_actual: return

        if target_slowmode > current_actual:
            # Rise fast
            await self._set_slowmode(channel, target_slowmode, score)
            self.cooldown_until = now + 15
        elif target_slowmode < current_actual:
            # Drop slow
            if now >= self.cooldown_until:
                await self._set_slowmode(channel, target_slowmode, score)
                self.cooldown_until = now + 10

    async def _set_slowmode(self, channel, seconds, score):
        try:
            await channel.edit(slowmode_delay=seconds, reason=f"Flow Monitor: Score {int(score)}")
            logger.info(f"Flow set to {seconds}s (Score: {int(score)})")
        except Exception as e:
            logger.error(f"Flow set error: {e}")

    # --- Commands ---
    
    flow_group = app_commands.Group(name="flow", description="Manage flow monitor settings.")

    @flow_group.command(name="status", description="Quickly check flow status.")
    @app_commands.check(is_sstaff)
    async def flow_status(self, interaction: Interaction):
        mpm, users = self.get_stats()
        channel = self.bot.get_channel(TARGET_CHANNEL_ID)
        sm = channel.slowmode_delay if channel else 0
        score = self.calculate_score(mpm, users, sm)
        
        await interaction.response.send_message(
            f"🌊 **Flow Status** | Score: `{int(score)}` | MPM: `{mpm}` | Users: `{users}` | Slowmode: `{sm}s`", 
            ephemeral=True
        )

    @flow_group.command(name="reload_db", description="Force reload thresholds from DB (Debug)")
    @app_commands.check(is_sstaff)
    async def flow_debug_reload(self, interaction: Interaction):
        await self._refresh_thresholds()
        await interaction.response.send_message("Reloaded thresholds from DB.", ephemeral=True)

    @flow_group.command(name="panel", description="Open the main Flow Monitor control panel.")
    @app_commands.check(is_sstaff)
    async def flow_panel(self, interaction: Interaction):
        view = FlowStatusView(self)
        embed = view.build_embed()
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

async def setup(bot):
    await bot.add_cog(FlowCog(bot))
