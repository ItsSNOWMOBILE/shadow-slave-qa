import discord
import aiosqlite
import re
import time
import io
import logging
from typing import Set, Optional, List
from urllib.parse import urlparse

from discord.ext import commands
from discord import app_commands, Interaction, ButtonStyle, Color
from discord.ui import View, Modal, TextInput, Button, LayoutView, Container, Section, TextDisplay, ActionRow, Separator

from core.config import config
from helpers import is_staff, is_hstaff, is_sstaff

# Setup Logger
logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────────────────────────
# Configuration & Constants
# ────────────────────────────────────────────────────────────────────────────────

DB_PATH = config.get("whitelist_db_path", "data/whitelist.db")
MEDIA_CHANNEL_ID = config.get("media_channel_id", 1009735299871559720)

# Regex for URLs:
# 1. Explicit: http:// or https:// (captured loosely until whitespace)
# 2. Implicit: domain.tld (Requires TLD to be >=2 letters, NO digits/symbols, to avoid '3.5k')
URL_REGEX = re.compile(
    r'(?:https?://[^\s]+)|(?:\b(?:[\w-]+\.)+[a-z]{2,}\b)', 
    re.IGNORECASE
)

INVITE_REGEX = re.compile(
    r'(?:https?://)?(?:www\.)?(?:discord\.(?:gg|io|me|li)|discord(?:app)?\.com/invite)/([a-zA-Z0-9\-]+)', 
    re.IGNORECASE
)

# Roles that ignore AutoMod
IMMUNE_ROLES = set(config.get("immune_roles", [
    982552003043553280, 1309609594397655090, 1274135005886414848,
    982593948482670592, 982992302651899934, 1309609540299522048,
    1283813017326190632, 1127585799433633862, 1270097330934386791,
    1312129330406752288
]))

# ────────────────────────────────────────────────────────────────────────────────
# UI Components (V2)
# ────────────────────────────────────────────────────────────────────────────────

class WhitelistPanel(LayoutView):
    def __init__(self, cog: 'AutoMod', interaction: Interaction = None):
        super().__init__()
        self.cog = cog
        # Optimistic update or fetch fresh depending on context
        self.update_content()
    
    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)
        
    def build_container(self) -> Container:
        container = Container(accent_color=Color(0x3498DB)) # Blue for Links
        
        # Header
        count = len(self.cog.whitelist_cache)
        role_count = len(IMMUNE_ROLES)
        
        container.add_item(TextDisplay("**🔗 Link AutoMod Config**"))
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        
        # Stats
        stats_text = (
            f"**Whitelisted Domains:** {count}\n"
            f"**Immune Roles:** {role_count}"
        )
        container.add_item(TextDisplay(f"**Status**\n{stats_text}"))
        
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        
        # Actions
        container.add_item(TextDisplay("**Management Actions**"))
        
        row = ActionRow()
        
        add_btn = Button(label="Add Domain", style=ButtonStyle.green, emoji="➕")
        add_btn.callback = self.add_cb
        row.add_item(add_btn)
        
        rem_btn = Button(label="Remove Domain", style=ButtonStyle.red, emoji="🗑️")
        rem_btn.callback = self.remove_cb
        row.add_item(rem_btn)
        
        view_btn = Button(label="View List", style=ButtonStyle.secondary, emoji="📋")
        view_btn.callback = self.view_list_cb
        row.add_item(view_btn)
        
        ref_btn = Button(label="Refresh", style=ButtonStyle.secondary, emoji="🔄")
        ref_btn.callback = self.refresh_cb
        row.add_item(ref_btn)

        container.add_item(row)
        return container

    async def add_cb(self, interaction: Interaction):
        await interaction.response.send_modal(AddDomainModal(self.cog, self))

    async def remove_cb(self, interaction: Interaction):
        await interaction.response.send_modal(RemoveDomainModal(self.cog, self))

    async def view_list_cb(self, interaction: Interaction):
        if not self.cog.whitelist_cache:
            return await interaction.response.send_message("The whitelist is currently empty.", ephemeral=True)

        sorted_list = sorted(list(self.cog.whitelist_cache))
        text_content = "\n".join(sorted_list)
        
        if len(text_content) < 1900:
            await interaction.response.send_message(f"**Whitelisted Domains:**\n```\n{text_content}\n```", ephemeral=True)
        else:
            file_stream = io.StringIO(text_content)
            discord_file = discord.File(file_stream, filename="whitelist.txt")
            await interaction.response.send_message("Whitelist is too long, attached as file:", file=discord_file, ephemeral=True)

    async def refresh_cb(self, interaction: Interaction):
        await interaction.response.defer()
        await self.cog._refresh_cache()
        self.update_content()
        await interaction.edit_original_response(view=self)


class AddDomainModal(Modal):
    def __init__(self, cog, parent_view):
        super().__init__(title="Add Allowed Domains")
        self.cog = cog
        self.parent_view = parent_view
        
        self.domains = TextInput(
            label="Domains (Space separated)",
            placeholder="example.com something.net",
            style=discord.TextStyle.paragraph,
            required=True
        )
        self.add_item(self.domains)

    async def on_submit(self, interaction: Interaction):
        if not self.cog.db:
            return await interaction.response.send_message("❌ DB Error", ephemeral=True)
            
        domains_list = self.domains.value.split()
        added_count = 0
        
        for item in domains_list:
            domain = self.cog.extract_domain(item)
            if domain and domain not in self.cog.whitelist_cache:
                try:
                    await self.cog.db.execute('INSERT OR IGNORE INTO whitelist (domain) VALUES (?)', (domain,))
                    self.cog.whitelist_cache.add(domain)
                    added_count += 1
                except Exception as e:
                    logger.error(f"Error adding domain {domain}: {e}")
        
        await self.cog.db.commit()
        
        # Update Panel
        self.parent_view.update_content()
        await interaction.response.edit_message(view=self.parent_view)
        await interaction.followup.send(f"✅ Added {added_count} domains.", ephemeral=True)


class RemoveDomainModal(Modal):
    def __init__(self, cog, parent_view):
        super().__init__(title="Remove Domains")
        self.cog = cog
        self.parent_view = parent_view
        
        self.domains = TextInput(
            label="Domains to Remove (Space separated)",
            placeholder="badsite.com error.net",
            style=discord.TextStyle.paragraph,
            required=True
        )
        self.add_item(self.domains)

    async def on_submit(self, interaction: Interaction):
        if not self.cog.db:
            return await interaction.response.send_message("❌ DB Error", ephemeral=True)

        domains_list = self.domains.value.split()
        removed_count = 0

        for item in domains_list:
            domain = self.cog.extract_domain(item)
            if domain in self.cog.whitelist_cache:
                await self.cog.db.execute('DELETE FROM whitelist WHERE domain = ?', (domain,))
                self.cog.whitelist_cache.discard(domain)
                removed_count += 1
        
        await self.cog.db.commit()

        # Update Panel
        self.parent_view.update_content()
        await interaction.response.edit_message(view=self.parent_view)
        await interaction.followup.send(f"🗑️ Removed {removed_count} domains.", ephemeral=True)


# ────────────────────────────────────────────────────────────────────────────────
# Main Cog
# ────────────────────────────────────────────────────────────────────────────────

class AutoMod(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db: Optional[aiosqlite.Connection] = None
        self.whitelist_cache: Set[str] = set()
        self.temp_permits = {}  # user_id -> expiration_timestamp

    async def cog_load(self):
        """Called when the Cog is loaded. Sets up DB and Cache."""
        try:
            self.db = await aiosqlite.connect(DB_PATH)
            await self.db.execute(
                'CREATE TABLE IF NOT EXISTS whitelist (domain TEXT PRIMARY KEY)'
            )
            await self.db.commit()
            await self._refresh_cache()
            logger.info("AutoMod: Database connected and cache loaded.")
        except Exception as e:
            logger.error(f"AutoMod: Failed to initialize database. {e}")

    async def cog_unload(self):
        if self.db:
            await self.db.close()
            logger.info("AutoMod: Database connection closed.")

    async def _refresh_cache(self):
        if not self.db: return
        async with self.db.execute('SELECT domain FROM whitelist') as cursor:
            rows = await cursor.fetchall()
            self.whitelist_cache = {row[0] for row in rows}

    # --- Domain Logic ---
    def extract_domain(self, url: str) -> str:
        if not url.startswith(('http://', 'https://')):
            url = 'http://' + url
        try:
            parsed = urlparse(url)
            domain = parsed.netloc.lower()
            if ':' in domain: domain = domain.split(':')[0]
            if domain.startswith('www.'): domain = domain[4:]
            return domain
        except Exception:
            return ""

    def is_domain_allowed(self, domain: str) -> bool:
        if not domain: return True
        if domain in self.whitelist_cache: return True
        parts = domain.split('.')
        for i in range(len(parts) - 1):
            parent = ".".join(parts[i:])
            if parent in self.whitelist_cache: return True
        return False

    # --- Event Listener ---
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot: return
        if message.author.guild_permissions.manage_messages: return
        
        if any(role.id in IMMUNE_ROLES for role in message.author.roles): return

        if message.author.id in self.temp_permits:
            if time.time() < self.temp_permits[message.author.id]: return
            else: del self.temp_permits[message.author.id]

        if message.channel.id == MEDIA_CHANNEL_ID:
            if not message.attachments:
                try: await message.delete()
                except: pass
                return

        content = message.content
        if INVITE_REGEX.search(content):
            await message.delete()
            return

        found_urls = URL_REGEX.findall(content)
        if not found_urls: return

        violation_found = False
        detected_domain = ""

        for url in found_urls:
            domain = self.extract_domain(url)
            if domain and not self.is_domain_allowed(domain):
                violation_found = True
                detected_domain = domain
                break
        
        if violation_found:
            try:
                await message.delete()
                msg = await message.channel.send(
                    f"⚠️ {message.author.mention}, links to `{detected_domain}` are not allowed."
                )
                await msg.delete(delay=5)
            except: pass

    # --- Commands ---

    # Replaces the old group with a single command to open the panel
    @app_commands.command(name="whitelist", description="Manage the URL whitelist.")
    @app_commands.check(is_sstaff)
    async def whitelist_panel(self, interaction: Interaction):
        view = WhitelistPanel(self, interaction)
        await interaction.response.send_message(view=view, ephemeral=True)

    link_group = app_commands.Group(name="link", description="Link management.")

    @link_group.command(name="permit", description="Temporarily allow a user to post links.")
    @app_commands.check(is_sstaff)
    async def temp_link_permit(self, interaction: Interaction, user: discord.Member, minutes: int = 5):
        expiration = time.time() + (minutes * 60)
        self.temp_permits[user.id] = expiration
        await interaction.response.send_message(
            f"🔓 {user.mention} is permitted to post links for **{minutes}** minutes.",
            ephemeral=True
        )

async def setup(bot):
    await bot.add_cog(AutoMod(bot))