import asyncio
import json
import os
import random
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands, Interaction, ButtonStyle
from discord.ext import commands
from discord.ui import View, Button
from discord.utils import utcnow

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

GIVEAWAY_FILE = "data/giveaways.json"

# ────────────────────────────────────────────────────────────────────────────────
# Views
# ────────────────────────────────────────────────────────────────────────────────

class GiveawayView(View):
    def __init__(self, bot, giveaway_id):
        super().__init__(timeout=None)
        self.bot = bot
        self.giveaway_id = giveaway_id

    @discord.ui.button(label="Join Giveaway", style=ButtonStyle.green, emoji="🎉", custom_id="join_giveaway_btn")
    async def join_button(self, interaction: Interaction, button: Button):
        # We need to access the Cog instance to get the data
        cog = self.bot.get_cog("Giveaway")
        if not cog:
            return await interaction.response.send_message("<:cancel:1364819269040345180> Error: Giveaway system not loaded.", ephemeral=True)

        # Retrieve data from memory
        giveaway_data = cog.giveaways.get(self.giveaway_id)

        if not giveaway_data:
            return await interaction.response.send_message("❌ This giveaway has ended or does not exist.", ephemeral=True)

        if interaction.user.id in giveaway_data["participants"]:
            return await interaction.response.send_message("⚠️ You are already entered in this giveaway!", ephemeral=True)

        # Add participant
        giveaway_data["participants"].append(interaction.user.id)
        cog.save_giveaways()

        await interaction.response.send_message(f"✅ You have entered the giveaway for **{giveaway_data['prize']}**!", ephemeral=True)

        # Update message count (visually)
        try:
            channel = self.bot.get_channel(giveaway_data["channel_id"])
            if channel:
                msg = await channel.fetch_message(giveaway_data["message_id"])
                embed = msg.embeds[0]
                # Update the specific field for participants (usually the first one)
                embed.set_field_at(0, name="Participants", value=str(len(giveaway_data["participants"])), inline=False)
                await msg.edit(embed=embed)
        except Exception:
            pass  # Fail silently if message was deleted

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class Giveaway(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.giveaways = {}
        self.load_giveaways()
        
    async def cog_load(self):
        # Restart timers for active giveaways
        asyncio.create_task(self.resume_giveaways())

    def load_giveaways(self):
        """Load giveaways from JSON into memory."""
        if not os.path.exists("data"):
            os.makedirs("data")
            
        if os.path.exists(GIVEAWAY_FILE):
            try:
                with open(GIVEAWAY_FILE, "r") as f:
                    self.giveaways = json.load(f)
            except json.JSONDecodeError:
                self.giveaways = {}
        else:
            self.giveaways = {}

    def save_giveaways(self):
        """Save memory state to JSON."""
        with open(GIVEAWAY_FILE, "w") as f:
            json.dump(self.giveaways, f, indent=4)

    async def resume_giveaways(self):
        """Resumes countdowns for any active giveaways on bot start."""
        await self.bot.wait_until_ready()
        
        to_remove = []
        
        for g_id, data in self.giveaways.items():
            # Register the view so the button works
            self.bot.add_view(GiveawayView(self.bot, g_id))
            
            end_time = datetime_from_iso(data["end_time"])
            now = utcnow()
            
            if now < end_time:
                delay = (end_time - now).total_seconds()
                asyncio.create_task(self.end_giveaway(g_id, delay))
            else:
                # If bot was offline when it ended, end it immediately
                asyncio.create_task(self.end_giveaway(g_id, 0))

    # ────────────────────────────────────────────────────────────────────────────────
    # Commands
    # ────────────────────────────────────────────────────────────────────────────────

    giveaway_group = app_commands.Group(name="giveaway", description="Manage Giveaways")

    @giveaway_group.command(name="start", description="Start a timed giveaway.")
    @app_commands.describe(
        duration="Duration (e.g. 1m, 1h, 1d)",
        winners="Number of winners",
        prize="The prize",
        channel="Target Channel"
    )
    async def start(
        self, 
        interaction: Interaction,
        duration: str,
        winners: int,
        prize: str,
        channel: discord.TextChannel
    ):
        if not interaction.user.guild_permissions.manage_messages:
            return await interaction.response.send_message("❌ You need 'Manage Messages' permissions.", ephemeral=True)

        # Parse Duration
        seconds = parse_duration(duration)
        if not seconds:
            return await interaction.response.send_message("❌ Invalid duration format. Use 1m, 1h, 1d.", ephemeral=True)

        end_time = utcnow() + timedelta(seconds=seconds)
        g_id = str(interaction.id)  # Unique ID based on interaction ID

        # Create Embed
        embed = discord.Embed(
            title="🎉 Giveaway! 🎉",
            description=f"**Prize:** {prize}\n**Ends:** <t:{int(end_time.timestamp())}:R>\n**Winners:** {winners}",
            color=discord.Color.gold()
        )
        embed.add_field(name="Participants", value="0", inline=False)
        embed.set_footer(text=f"Hosted by {interaction.user.display_name}")

        # Send Message
        view = GiveawayView(self.bot, g_id)
        try:
            msg = await channel.send(embed=embed, view=view)
        except discord.Forbidden:
            return await interaction.response.send_message(f"❌ I cannot send messages in {channel.mention}.", ephemeral=True)

        # Save Data
        self.giveaways[g_id] = {
            "channel_id": channel.id,
            "message_id": msg.id,
            "end_time": end_time.isoformat(),
            "winners": winners,
            "prize": prize,
            "participants": []
        }
        self.save_giveaways()

        await interaction.response.send_message(f"<:success:1364819193203261450> Giveaway started in {channel.mention}!", ephemeral=True)
        
        # Start Timer
        asyncio.create_task(self.end_giveaway(g_id, seconds))

    async def end_giveaway(self, g_id, delay):
        if delay > 0:
            await asyncio.sleep(delay)

        if g_id not in self.giveaways:
            return

        data = self.giveaways.pop(g_id)
        self.save_giveaways()

        channel = self.bot.get_channel(data["channel_id"])
        if not channel:
            return

        # Fetch message to disable button
        try:
            msg = await channel.fetch_message(data["message_id"])
            await msg.edit(view=None)  # Remove button
        except Exception:
            pass

        participants = data["participants"]
        prize = data["prize"]

        if not participants:
            return await channel.send(f"<:cancel:1364819269040345180> Giveaway for **{prize}** ended, but nobody entered!")

        # Select Winners
        count = min(len(participants), data["winners"])
        winner_ids = random.sample(participants, count)
        mentions = ", ".join(f"<@{uid}>" for uid in winner_ids)

        # Announce
        embed = discord.Embed(
            title="🎉 Giveaway Ended! 🎉",
            description=f"**Prize:** {prize}\n**Winners:** {mentions}",
            color=discord.Color.green()
        )
        embed.set_footer(text=f"{len(participants)} total entrants.")
        
        await channel.send(content=f"Congratulations {mentions}!", embed=embed)

# ────────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────────

def parse_duration(duration_str: str) -> int:
    """Parses 1m, 1h, 1d into seconds. Returns 0 if invalid."""
    mapping = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    unit = duration_str[-1].lower()
    try:
        val = int(duration_str[:-1])
        return val * mapping.get(unit, 0)
    except ValueError:
        return 0

def datetime_from_iso(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str).replace(tzinfo=timezone.utc)

async def setup(bot):
    await bot.add_cog(Giveaway(bot))