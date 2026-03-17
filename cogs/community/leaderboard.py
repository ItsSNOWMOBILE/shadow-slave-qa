import discord
from discord import app_commands, Interaction, ButtonStyle, Color
from discord.ext import commands
from discord.ui import Button, LayoutView, Container, Section, TextDisplay, ActionRow, Separator
import math
import os
import aiosqlite
from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

LEADERBOARD_CONFIG = {
    "level":      {"db": "data/maki.db",   "table": "xp_data",    "column": "level",   "display": "Level"},
    "daily":      {"db": "data/maki.db", "table": "daily",      "column": "streak",  "display": "Day Streak"},
    "money":      {"db": "data/maki.db", "table": "coins",      "column": "balance", "display": "Credits"},
    "reputation": {"db": "data/maki.db", "table": "reputation", "column": "rep",     "display": "Rep"},
    "xp":         {"db": "data/maki.db",   "table": "xp_data",    "column": "xp",      "display": "Total XP"},
    "summary":    {"db": "data/chapters.db",  "table": "summaries",  "column": "author_id", "display": "Summaries", "custom_query": True},
}

# ────────────────────────────────────────────────────────────────────────────────
# Layout View (CV2)
# ────────────────────────────────────────────────────────────────────────────────

class LeaderboardLayout(LayoutView):
    def __init__(self, bot, data, metric, display_name):
        super().__init__(timeout=180)
        self.bot = bot
        self.full_data = data
        self.metric = metric
        self.display_name = display_name
        
        self.page = 1
        self.per_page = 10 
        # Calculate max pages
        self.max_page = max(1, math.ceil(len(self.full_data) / self.per_page))
        if self.page > self.max_page: self.page = self.max_page
        
        self.update_content()

    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)
    
    def build_container(self) -> Container:
        container = Container(accent_color=Color(0xF1C40F)) # Gold
        
        # Header
        container.add_item(TextDisplay(f"# 🏆 {self.metric.capitalize()} Leaderboard"))

        # Data Slicing
        start = (self.page - 1) * self.per_page
        end = start + self.per_page
        visible_data = self.full_data[start:end]
        
        if not visible_data:
            container.add_item(TextDisplay("*No data found.*"))
        
        for idx, (user_id, value) in enumerate(visible_data):
            rank = start + idx + 1
            
            # Icon
            if rank == 1: icon = "🥇"
            elif rank == 2: icon = "🥈"
            elif rank == 3: icon = "🥉"
            else: icon = f"#{rank}"
            
            # User
            user = self.bot.get_user(user_id)
            name = user.display_name if user else f"User {user_id}"
            
            val_fmt = f"{value:,}"
            
            # Using Section
            header = f"{icon} **{name}**"
            body = f"**{val_fmt}** {self.display_name}"
            
            # Fix: Section requires an accessory. We use a disabled button as a "Rank Badge".
            badge_style = ButtonStyle.primary if rank <= 3 else ButtonStyle.secondary
            rank_btn = Button(label=f"Rank #{rank}", disabled=True, style=badge_style)
            
            container.add_item(Section(f"{header}\n{body}", accessory=rank_btn))

        # Pagination Action Row
        nav_row = ActionRow()
        
        prev_btn = Button(label="◀️", disabled=(self.page <= 1))
        prev_btn.callback = self.prev_cb
        nav_row.add_item(prev_btn)
        
        indicator = Button(label=f"Page {self.page}/{self.max_page}", disabled=True, style=ButtonStyle.secondary)
        nav_row.add_item(indicator)
        
        next_btn = Button(label="▶️", disabled=(self.page >= self.max_page))
        next_btn.callback = self.next_cb
        nav_row.add_item(next_btn)
        
        container.add_item(nav_row)
        
        return container

    async def prev_cb(self, interaction: Interaction):
        self.page -= 1
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def next_cb(self, interaction: Interaction):
        self.page += 1
        self.update_content()
        await interaction.response.edit_message(view=self)

# ────────────────────────────────────────────────────────────────────────────────
# Cog
# ────────────────────────────────────────────────────────────────────────────────

class LeaderboardCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="leaderboard", description="View server leaderboards.")
    @app_commands.describe(category="Choose a metric")
    @app_commands.choices(category=[app_commands.Choice(name=k, value=k) for k in LEADERBOARD_CONFIG.keys()])
    async def leaderboard(
        self, 
        interaction: Interaction, 
        category: app_commands.Choice[str]
    ):
        await interaction.response.defer()

        metric = category.value
        if metric not in LEADERBOARD_CONFIG:
            return await interaction.followup.send("❌ Invalid category.", ephemeral=True)

        config_data = LEADERBOARD_CONFIG[metric]
        db_path = config_data["db"]
        table_name = config_data["table"]
        col_name = config_data["column"]
        display_name = config_data["display"]
        is_custom = config_data.get("custom_query", False)

        # Fetch Data (Async)
        data = []
        try:
            if not os.path.exists(db_path):
                 return await interaction.followup.send(f"📉 The **{metric}** leaderboard is currently empty (DB absent).", ephemeral=True)

            async with aiosqlite.connect(db_path) as db:
                # Check table
                async with db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
                ) as cursor:
                    if not await cursor.fetchone():
                        return await interaction.followup.send(f"⚠️ No data found (Table `{table_name}` does not exist yet).", ephemeral=True)

                # Custom query for summary counts (GROUP BY author_id)
                if is_custom and metric == "summary":
                    query = f"SELECT {col_name}, COUNT(*) as count FROM {table_name} GROUP BY {col_name} ORDER BY count DESC LIMIT 100"
                else:
                    query = f"SELECT user_id, {col_name} FROM {table_name} ORDER BY {col_name} DESC LIMIT 100"
                
                async with db.execute(query) as cursor:
                    data = await cursor.fetchall()
        except Exception as e:
            return await interaction.followup.send(f"❌ Database error: {e}", ephemeral=True)

        if not data:
            return await interaction.followup.send(f"📉 The **{metric}** leaderboard is currently empty.", ephemeral=True)

        # Create Layout
        view = LeaderboardLayout(self.bot, data, metric, display_name)
        await interaction.followup.send(view=view) # Not ephemeral, usually leaderboards are shared

async def setup(bot):
    await bot.add_cog(LeaderboardCog(bot))