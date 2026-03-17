from __future__ import annotations
import re
import aiosqlite
import asyncio
import os
import io
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any, Tuple, Set
import openpyxl

import discord
from discord import app_commands, Interaction, ButtonStyle, TextStyle, Color, ChannelType
from discord.ext import commands
from discord.ui import View, Modal, TextInput, Button, LayoutView, Container, Section, TextDisplay, ActionRow, Separator, Select, ChannelSelect

from helpers import is_staff
from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

DB_PATH = config.get("reaction_db_path", "data/reaction_filter.db")
GUILD_IDS = [config.get("guild_id", 982182985862377522)]

# Q&A Settings
QNA_GUILD_ID = config.get("guild_id", 982182985862377522)
QNA_CHANNEL_ID = config.get("qna_channel_id", 1426991357615935731)
QNA_COOLDOWN = 120
QNA_LOG_FILE = "data/qna_log.xlsx"

# Colors
CATEGORY_COLOR = {
    "Obscene gesture": 0xE63946, "NSFW / explicit": 0xD32F2F,
    "NSFW / suggestive": 0xFF8C00, "Pregnancy": 0x9C27B0,
    "Scatological": 0x8D5524, "Other": 0x5865F2,
}

# Defaults
DEFAULT_LOG_CHANNEL_ID = 1091159914837180496
ALLOWED_CATEGORIES = set(CATEGORY_COLOR.keys())

# Text Normalization Utils
FITZPATRICK = {chr(x) for x in range(0x1F3FB, 0x1F3FF + 1)}
VS16, ZWJ = "\uFE0F", "\u200D"

def normalize_emoji(s: str) -> str:
    return "".join(ch for ch in s if ch not in FITZPATRICK and ch not in (VS16, ZWJ))

# ────────────────────────────────────────────────────────────────────────────────
# Database Schema
# ────────────────────────────────────────────────────────────────────────────────

async def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS guild_config (guild_id INTEGER PRIMARY KEY, log_channel_id INTEGER)")
        await db.execute("CREATE TABLE IF NOT EXISTS allowed_channels (guild_id INTEGER, channel_id INTEGER, PRIMARY KEY (guild_id, channel_id))")
        await db.execute("CREATE TABLE IF NOT EXISTS blocked_unicode (guild_id INTEGER, emoji TEXT, PRIMARY KEY (guild_id, emoji))")
        await db.execute("CREATE TABLE IF NOT EXISTS blocked_custom_names (guild_id INTEGER, name TEXT, PRIMARY KEY (guild_id, name))")
        await db.execute("CREATE TABLE IF NOT EXISTS blocked_custom_ids (guild_id INTEGER, emoji_id INTEGER, PRIMARY KEY (guild_id, emoji_id))")
        await db.execute("CREATE TABLE IF NOT EXISTS blocked_name_substrings (guild_id INTEGER, substr TEXT, category TEXT, PRIMARY KEY (guild_id, substr))")
        await db.execute("CREATE TABLE IF NOT EXISTS blocked_name_regex (guild_id INTEGER, pattern TEXT, category TEXT, PRIMARY KEY (guild_id, pattern))")
        await db.execute("CREATE TABLE IF NOT EXISTS nsfw_keywords (guild_id INTEGER, keyword TEXT, PRIMARY KEY (guild_id, keyword))")
        await db.execute("CREATE TABLE IF NOT EXISTS blocked_users_global (guild_id INTEGER, user_id INTEGER, PRIMARY KEY (guild_id, user_id))")
        await db.execute("CREATE TABLE IF NOT EXISTS blocked_users_channel (guild_id INTEGER, channel_id INTEGER, user_id INTEGER, PRIMARY KEY (guild_id, channel_id, user_id))")
        await db.execute("CREATE TABLE IF NOT EXISTS qna_submissions (user_id INTEGER, message_id INTEGER, timestamp TEXT, question_text TEXT, PRIMARY KEY (user_id, message_id))")
        
        # Migration: Check if question_text exists (for existing tables)
        async with db.execute("PRAGMA table_info(qna_submissions)") as cursor:
            columns = [row[1] for row in await cursor.fetchall()]
            if 'question_text' not in columns:
                try:
                    await db.execute("ALTER TABLE qna_submissions ADD COLUMN question_text TEXT")
                except Exception as e:
                    print(f"Migration error (question_text): {e}")

        await db.commit()

# ────────────────────────────────────────────────────────────────────────────────
# Components V2 UI: Management Panel
# ────────────────────────────────────────────────────────────────────────────────

class EmojiPanelLayout(LayoutView):
    def __init__(self, cog: 'ReactionFilterCog', guild_id: int):
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.update_content()
    
    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)
        
    def build_container(self) -> Container:
        cache = self.cog.cache.get(self.guild_id, {})
        
        container = Container(accent_color=Color(0x5865F2))
        container.add_item(TextDisplay("# 🛡️ Reaction Filter Config"))
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        
        # Stats
        u_cnt = len(cache.get('unicode', set()))
        n_cnt = len(cache.get('names', set()))
        r_cnt = len(cache.get('regex', []))
        kw_cnt = len(cache.get('nsfw_keywords', set()))
        bug_cnt = len(cache.get('blocked_users_global', set()))
        buc_cnt = len(cache.get('blocked_users_channel', {})) # This is a dict of channel_id -> set(user_ids)
        
        stats_text = (
            f"**Unicode Blocked:** {u_cnt}\n"
            f"**Custom Names:** {n_cnt}\n"
            f"**Regex/Patterns:** {r_cnt}\n"
            f"**NSFW Keywords:** {kw_cnt}\n"
            f"**Blocked Users:** {bug_cnt} (G) / {buc_cnt} (C-Rules)"
        )
        container.add_item(TextDisplay(f"**Stats**\n{stats_text}"))
        
        log_ch = cache.get('log_channel_id')
        log_text = f"<#{log_ch}>" if log_ch else "Not Set (Default: 1091159914837180496)"
        
        edit_log_btn = Button(style=ButtonStyle.secondary, emoji="✏️")
        edit_log_btn.callback = self.edit_log_channel_cb
        
        container.add_item(Section(f"**Log Channel**\n{log_text}", accessory=edit_log_btn))
        
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        
        # Actions
        container.add_item(TextDisplay("**Management Actions**"))
        row = ActionRow()
        
        add_btn = Button(label="Add Rule", style=ButtonStyle.green, emoji="➕")
        add_btn.callback = self.add_rule_cb
        row.add_item(add_btn)
        
        rem_btn = Button(label="Remove Rule", style=ButtonStyle.red, emoji="🗑️")
        rem_btn.callback = self.remove_rule_cb
        row.add_item(rem_btn)
        
        ref_btn = Button(label="Refresh Cache", style=ButtonStyle.secondary, emoji="🔄")
        ref_btn.callback = self.refresh_cb
        row.add_item(ref_btn)

        container.add_item(row)
        
        # User Management Row
        user_row = ActionRow()
        user_add_btn = Button(label="Block User", style=ButtonStyle.danger, emoji="👤")
        user_add_btn.callback = self.block_user_cb
        user_row.add_item(user_add_btn)

        user_rem_btn = Button(label="Unblock User", style=ButtonStyle.success, emoji="🔓")
        user_rem_btn.callback = self.unblock_user_cb
        user_row.add_item(user_rem_btn)
        
        container.add_item(user_row)

        # View Rules Dropdown
        view_row = ActionRow()
        view_row.add_item(RuleSelect(self.cog, self.guild_id))
        container.add_item(view_row)

        return container
        
    async def add_rule_cb(self, interaction: Interaction):
        await interaction.response.send_modal(AddRuleModal(self.cog, self.guild_id, self))

    async def remove_rule_cb(self, interaction: Interaction):
        await interaction.response.send_modal(RemoveRuleModal(self.cog, self.guild_id, self))
        
    async def refresh_cb(self, interaction: Interaction):
        await interaction.response.defer()
        await self.cog.rebuild_cache(self.guild_id)
        self.update_content()
        await interaction.edit_original_response(view=self)

    async def edit_log_channel_cb(self, interaction: Interaction):
        await interaction.response.edit_message(view=LogChannelSettingsView(self.cog, self.guild_id, self))

    async def block_user_cb(self, interaction: Interaction):
        await interaction.response.send_modal(RestrictUserModal(self.cog, self.guild_id, self))

    async def unblock_user_cb(self, interaction: Interaction):
        await interaction.response.send_modal(UnrestrictUserModal(self.cog, self.guild_id, self))

class LogChannelSettingsView(View):
    def __init__(self, cog, guild_id, parent_view):
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.parent_view = parent_view
        
        # Channel Select
        self.channel_select = ChannelSelect(
            placeholder="Select new Log Channel...",
            channel_types=[ChannelType.text],
            min_values=1, 
            max_values=1
        )
        self.channel_select.callback = self.select_callback
        self.add_item(self.channel_select)
        
        # Back Button
        back_btn = Button(label="Back", style=ButtonStyle.secondary)
        back_btn.callback = self.back_callback
        self.add_item(back_btn)

    async def select_callback(self, interaction: Interaction):
        channel = self.channel_select.values[0]
        async with aiosqlite.connect(DB_PATH) as db:
             await db.execute("UPDATE guild_config SET log_channel_id=? WHERE guild_id=?", (channel.id, self.guild_id))
             await db.commit()
        
        await self.cog.rebuild_cache(self.guild_id)
        self.parent_view.update_content()
        await interaction.response.edit_message(view=self.parent_view)

    async def back_callback(self, interaction: Interaction):
        await interaction.response.edit_message(view=self.parent_view)

class AddRuleModal(Modal):
    def __init__(self, cog, guild_id, parent_view: EmojiPanelLayout = None):
        super().__init__(title="Add Blocking Rule")
        self.cog = cog
        self.guild_id = guild_id
        self.parent_view = parent_view
        
        self.type = TextInput(label="Type (unicode/name/regex/id)", placeholder="name", max_length=10, min_length=2)
        self.val = TextInput(label="Value", placeholder="eggplant")
        self.cat = TextInput(label="Category (Optional)", placeholder="NSFW / suggestive", required=False)
        self.add_item(self.type)
        self.add_item(self.val)
        self.add_item(self.cat)

    async def on_submit(self, interaction: Interaction):
        t = self.type.value.strip().lower()
        v = self.val.value.strip()
        c = self.cat.value.strip() if self.cat.value else "Other"
        
        async with aiosqlite.connect(DB_PATH) as db:
            if t == 'unicode':
                await db.execute("INSERT OR IGNORE INTO blocked_unicode (guild_id, emoji) VALUES (?,?)", (self.guild_id, normalize_emoji(v)))
            elif t == 'name':
                await db.execute("INSERT OR IGNORE INTO blocked_custom_names (guild_id, name) VALUES (?,?)", (self.guild_id, v.lower()))
            elif t == 'regex':
                await db.execute("INSERT OR REPLACE INTO blocked_name_regex (guild_id, pattern, category) VALUES (?,?,?)", (self.guild_id, v, c))
            elif t == 'id':
                try:
                    ival = int(v)
                    await db.execute("INSERT OR IGNORE INTO blocked_custom_ids (guild_id, emoji_id) VALUES (?,?)", (self.guild_id, ival))
                except ValueError:
                    return await interaction.response.send_message("Invalid ID. Must be integer.", ephemeral=True)
            else:
                return await interaction.response.send_message("Invalid type. Use: unicode, name, regex, or id.", ephemeral=True)
            await db.commit()
            
        await self.cog.rebuild_cache(self.guild_id)
        if self.parent_view:
            self.parent_view.update_content()
            await interaction.response.edit_message(view=self.parent_view)
        else:
            await interaction.response.send_message(f"✅ Added {t}: `{v}`", ephemeral=True)

class RemoveRuleModal(Modal):
    def __init__(self, cog, guild_id, parent_view: EmojiPanelLayout = None):
        super().__init__(title="Remove Rule")
        self.cog = cog
        self.guild_id = guild_id
        self.parent_view = parent_view
        
        self.type = TextInput(label="Type (unicode/name/regex/id)", placeholder="name")
        self.val = TextInput(label="Value to Remove", placeholder="eggplant")
        self.add_item(self.type)
        self.add_item(self.val)

    async def on_submit(self, interaction: Interaction):
        t = self.type.value.strip().lower()
        v = self.val.value.strip()
        
        async with aiosqlite.connect(DB_PATH) as db:
            if t == 'unicode':
                await db.execute("DELETE FROM blocked_unicode WHERE guild_id=? AND emoji=?", (self.guild_id, normalize_emoji(v)))
            elif t == 'name':
                await db.execute("DELETE FROM blocked_custom_names WHERE guild_id=? AND name=?", (self.guild_id, v.lower()))
            elif t == 'regex':
                await db.execute("DELETE FROM blocked_name_regex WHERE guild_id=? AND pattern=?", (self.guild_id, v))
            elif t == 'id':
                try:
                    ival = int(v)
                    await db.execute("DELETE FROM blocked_custom_ids WHERE guild_id=? AND emoji_id=?", (self.guild_id, ival))
                except ValueError:
                    return await interaction.response.send_message("Invalid ID.", ephemeral=True)
            else:
                return await interaction.response.send_message("Invalid type.", ephemeral=True)
            await db.commit()
            
        await self.cog.rebuild_cache(self.guild_id)
        if self.parent_view:
            self.parent_view.update_content()
            await interaction.response.edit_message(view=self.parent_view)
        else:
            await interaction.response.send_message(f"🗑️ Removed {t}: `{v}`", ephemeral=True)

class RestrictUserModal(Modal):
    def __init__(self, cog, guild_id, parent_view: EmojiPanelLayout = None):
        super().__init__(title="Block User from Reacting")
        self.cog = cog
        self.guild_id = guild_id
        self.parent_view = parent_view
        
        self.user_id = TextInput(label="User ID", placeholder="123456789012345678", min_length=15, max_length=20)
        self.scope = TextInput(label="Scope (global / channel)", placeholder="global", default="global")
        self.channel_id = TextInput(label="Channel ID (if scope=channel)", placeholder="Leave empty for global", required=False)
        
        self.add_item(self.user_id)
        self.add_item(self.scope)
        self.add_item(self.channel_id)

    async def on_submit(self, interaction: Interaction):
        try:
            uid = int(self.user_id.value.strip())
        except ValueError:
            return await interaction.response.send_message("Invalid User ID.", ephemeral=True)
            
        scope = self.scope.value.strip().lower()
        
        async with aiosqlite.connect(DB_PATH) as db:
            if 'channel' in scope:
                try:
                    cid = int(self.channel_id.value.strip())
                except ValueError:
                    return await interaction.response.send_message("Channel ID is required for channel scope.", ephemeral=True)
                
                await db.execute("INSERT OR IGNORE INTO blocked_users_channel (guild_id, channel_id, user_id) VALUES (?,?,?)", (self.guild_id, cid, uid))
                msg = f"🚫 Blocked user `{uid}` in <#{cid}>"
            else:
                await db.execute("INSERT OR IGNORE INTO blocked_users_global (guild_id, user_id) VALUES (?,?)", (self.guild_id, uid))
                msg = f"🚫 Blocked user `{uid}` globally."
            
            await db.commit()
            
        await self.cog.rebuild_cache(self.guild_id)
        if self.parent_view:
            self.parent_view.update_content()
            await interaction.response.edit_message(view=self.parent_view)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

class UnrestrictUserModal(Modal):
    def __init__(self, cog, guild_id, parent_view: EmojiPanelLayout = None):
        super().__init__(title="Unblock User")
        self.cog = cog
        self.guild_id = guild_id
        self.parent_view = parent_view
        
        self.user_id = TextInput(label="User ID", placeholder="123456789012345678")
        self.scope = TextInput(label="Scope (global / channel)", placeholder="global")
        self.channel_id = TextInput(label="Channel ID (if scope=channel)", placeholder="Leave empty for global", required=False)
        
        self.add_item(self.user_id)
        self.add_item(self.scope)
        self.add_item(self.channel_id)

    async def on_submit(self, interaction: Interaction):
        try:
            uid = int(self.user_id.value.strip())
        except ValueError:
            return await interaction.response.send_message("Invalid User ID.", ephemeral=True)
            
        scope = self.scope.value.strip().lower()
        
        async with aiosqlite.connect(DB_PATH) as db:
            if 'channel' in scope:
                try:
                    cid = int(self.channel_id.value.strip())
                    await db.execute("DELETE FROM blocked_users_channel WHERE guild_id=? AND channel_id=? AND user_id=?", (self.guild_id, cid, uid))
                    msg = f"🔓 Unblocked user `{uid}` in <#{cid}>"
                except ValueError:
                    return await interaction.response.send_message("Channel ID required.", ephemeral=True)
            else:
                await db.execute("DELETE FROM blocked_users_global WHERE guild_id=? AND user_id=?", (self.guild_id, uid))
                msg = f"🔓 Unblocked user `{uid}` globally."
            
            await db.commit()
            
        await self.cog.rebuild_cache(self.guild_id)
        if self.parent_view:
            self.parent_view.update_content()
            await interaction.response.edit_message(view=self.parent_view)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

class RuleSelect(Select):
    def __init__(self, cog, guild_id):
        options = [
            discord.SelectOption(label="Blocked Unicode", value="unicode", emoji="🛑", description="View blocked unicode emojis"),
            discord.SelectOption(label="Blocked Names", value="names", emoji="🚫", description="View blocked custom emoji names"),
            discord.SelectOption(label="NSFW Keywords", value="nsfw_keywords", emoji="🔞", description="View blocked keywords"),
            discord.SelectOption(label="Regex Patterns", value="regex", emoji="🧩", description="View active regex patterns"),
            discord.SelectOption(label="Blocked Users (Global)", value="blocked_users_global", emoji="🌎", description="View globally blocked users"),
            discord.SelectOption(label="Blocked Users (Channel)", value="blocked_users_channel", emoji="📺", description="View channel-specific blocks"),
        ]
        super().__init__(placeholder="View Active Rules...", min_values=1, max_values=1, options=options)
        self.cog = cog
        self.guild_id = guild_id

    async def callback(self, interaction: Interaction):
        val = self.values[0]
        cache = self.cog.cache.get(self.guild_id, {})
        
        content_list = []
        title = "Active Rules"
        
        if val == "unicode":
            content_list = list(cache.get('unicode', []))
            title = "🛑 Blocked Unicode Emojis"
        elif val == "names":
            content_list = list(cache.get('names', []))
            title = "🚫 Blocked Custom Names"
        elif val == "nsfw_keywords":
            content_list = list(cache.get('nsfw_keywords', []))
            title = "🔞 NSFW Keywords"
        elif val == "regex":
            # regex list is [(pattern_obj, category), ...]
            regex_data = cache.get('regex', [])
            content_list = [f"`{p.pattern}` ({c})" for p, c in regex_data]
            title = "🧩 Regex Patterns"
        elif val == "blocked_users_global":
            content_list = [str(uid) for uid in cache.get('blocked_users_global', [])]
            title = "🌎 Globally Blocked Users"
        elif val == "blocked_users_channel":
            chan_map = cache.get('blocked_users_channel', {})
            content_list = []
            for cid, uids in chan_map.items():
                content_list.append(f"<#{cid}>: " + ", ".join(str(u) for u in uids))
            title = "📺 Channel Blocked Users"

        if not content_list:
            return await interaction.response.send_message(f"**{title}**\n*(None defined)*", ephemeral=True)

        content_str = "\n".join(sorted(content_list))
        
        if len(content_str) > 1900:
            file = discord.File(io.StringIO(content_str), filename=f"{val}_rules.txt")
            await interaction.response.send_message(f"**{title}** (Too long for text, see file):", file=file, ephemeral=True)
        else:
            await interaction.response.send_message(f"**{title}**\n{content_str}", ephemeral=True)

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class ReactionFilterCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._qna_last_submission: Dict[int, datetime] = {}
        
        # In-Memory Cache to avoid DB hits on every reaction
        self.cache: Dict[int, Dict[str, Any]] = {}

    async def cog_load(self):
        await init_db()
        # Register persistent Q&A view
        self.bot.add_view(self.QnaButtonView(self))

    async def _get_guild_cache(self, guild_id: int) -> Dict[str, Any]:
        """Fetches guild config from Cache, populating it from DB if missing."""
        if guild_id in self.cache:
            return self.cache[guild_id]
        return await self.rebuild_cache(guild_id)

    async def rebuild_cache(self, guild_id: int) -> Dict[str, Any]:
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            
            # Ensure base config exists
            await db.execute("INSERT OR IGNORE INTO guild_config (guild_id, log_channel_id) VALUES (?, ?)", (guild_id, DEFAULT_LOG_CHANNEL_ID))
            await db.commit()

            # Load Data
            async with db.execute("SELECT log_channel_id FROM guild_config WHERE guild_id=?", (guild_id,)) as cursor:
                log_ch = (await cursor.fetchone())[0]

            async with db.execute("SELECT channel_id FROM allowed_channels WHERE guild_id=?", (guild_id,)) as cursor:
                allowed = {r[0] for r in await cursor.fetchall()}

            async with db.execute("SELECT emoji FROM blocked_unicode WHERE guild_id=?", (guild_id,)) as cursor:
                unicode = {r[0] for r in await cursor.fetchall()}

            async with db.execute("SELECT name FROM blocked_custom_names WHERE guild_id=?", (guild_id,)) as cursor:
                names = {r[0] for r in await cursor.fetchall()}

            async with db.execute("SELECT emoji_id FROM blocked_custom_ids WHERE guild_id=?", (guild_id,)) as cursor:
                ids = {r[0] for r in await cursor.fetchall()}

            async with db.execute("SELECT substr, category FROM blocked_name_substrings WHERE guild_id=?", (guild_id,)) as cursor:
                substrs = {r[0]: r[1] for r in await cursor.fetchall()}

            async with db.execute("SELECT keyword FROM nsfw_keywords WHERE guild_id=?", (guild_id,)) as cursor:
                keywords = {r[0] for r in await cursor.fetchall()}
            
            # Compile Regex
            regex_list = []
            async with db.execute("SELECT pattern, category FROM blocked_name_regex WHERE guild_id=?", (guild_id,)) as cursor:
                rows = await cursor.fetchall()
                for row in rows:
                    try:
                        regex_list.append((re.compile(row['pattern'], re.IGNORECASE), row['category']))
                    except re.error:
                        pass

            # Blocked Users
            async with db.execute("SELECT user_id FROM blocked_users_global WHERE guild_id=?", (guild_id,)) as cursor:
                blocked_global = {r[0] for r in await cursor.fetchall()}

            blocked_channel = {}
            async with db.execute("SELECT channel_id, user_id FROM blocked_users_channel WHERE guild_id=?", (guild_id,)) as cursor:
                for row in await cursor.fetchall():
                    cid, uid = row[0], row[1]
                    if cid not in blocked_channel: blocked_channel[cid] = set()
                    blocked_channel[cid].add(uid)

            self.cache[guild_id] = {
                'log_channel_id': log_ch,
                'allowed_channels': allowed,
                'unicode': unicode,
                'names': names,
                'ids': ids,
                'substrings': substrs,
                'nsfw_keywords': keywords,
                'regex': regex_list,
                'blocked_users_global': blocked_global,
                'blocked_users_channel': blocked_channel
            }
            return self.cache[guild_id]

    def invalidate_cache(self, guild_id: int):
        if guild_id in self.cache:
            del self.cache[guild_id]

    # ────────────────────────────────────────────────────────────────────────
    # Filtering Logic
    # ────────────────────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        if not payload.guild_id or (self.bot.user and payload.user_id == self.bot.user.id):
            return

        cache = await self._get_guild_cache(payload.guild_id)
        if payload.channel_id in cache['allowed_channels']:
            return

        emoji = payload.emoji
        is_blocked = False
        category = "Other"
        match_info = None
        norm_emoji = None

        # 0. User Permission Check
        if payload.user_id in cache.get('blocked_users_global', set()):
            is_blocked = True
            category = "User Restricted (Global)"
        
        elif payload.channel_id in cache.get('blocked_users_channel', {}) and \
             payload.user_id in cache['blocked_users_channel'][payload.channel_id]:
            is_blocked = True
            category = "User Restricted (Channel)"

        if not is_blocked:
            # 1. Unicode Check
            if emoji.id is None:
                norm_emoji = normalize_emoji(str(emoji))
                if norm_emoji in cache['unicode']:
                    is_blocked = True
                    category = "Obscene gesture" # Default fallback
        
        # 2. Custom Emoji / Name Check
        else:
            name_lc = (emoji.name or "").lower()
            
            # A. ID Match
            if emoji.id in cache['ids']:
                is_blocked = True
                category = "Other"

            # B. Exact Name Match
            elif name_lc in cache['names']:
                is_blocked = True
                category = "Other"

            # C. NSFW Keyword Match (Tokenized)
            elif any(kw in name_lc.split("_") for kw in cache['nsfw_keywords']):
                is_blocked = True
                category = "NSFW / explicit"
                match_info = "Keyword match"

            # D. Pregnancy Hardcode
            elif "pregnan" in name_lc:
                is_blocked = True
                category = "Pregnancy"

            # E. Substring Config Match
            else:
                for sub, cat in cache['substrings'].items():
                    if sub in name_lc:
                        is_blocked = True
                        category = cat
                        match_info = f"Substring: {sub}"
                        break
                
                # F. Regex Match
                if not is_blocked:
                    for pattern, cat in cache['regex']:
                        if pattern.search(name_lc):
                            is_blocked = True
                            category = cat
                            match_info = f"Regex: {pattern.pattern}"
                            break

        if is_blocked:
            await self.remove_and_log(payload, emoji, category, norm_emoji, match_info)

    async def remove_and_log(self, payload, emoji, category, norm, info):
        channel = self.bot.get_channel(payload.channel_id)
        if not channel: return

        removed_ok = False
        error_text = None
        
        try:
            message = await channel.fetch_message(payload.message_id)
            user = self.bot.get_user(payload.user_id) or await self.bot.fetch_user(payload.user_id)
            await message.remove_reaction(emoji, user)
            removed_ok = True
        except Exception as e:
            error_text = str(e)

        # Logging
        cache = self.cache.get(payload.guild_id) # Should exist since we called _get_guild_cache
        if not cache: return
        log_channel_id = cache['log_channel_id']
        if not log_channel_id: return

        log_channel = self.bot.get_channel(log_channel_id)
        if not log_channel: return

        embed = discord.Embed(
            title=f"Reaction {'Removed' if removed_ok else 'Detected'}",
            color=CATEGORY_COLOR.get(category, 0x5865F2),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="User", value=f"<@{payload.user_id}>")
        embed.add_field(name="Channel", value=f"<#{payload.channel_id}>")
        embed.add_field(name="Emoji", value=str(emoji) if emoji.id is None else f"`:{emoji.name}:`")
        embed.add_field(name="Category", value=category)
        if info: embed.add_field(name="Match Info", value=info)
        if error_text: embed.add_field(name="Error", value=error_text)
        
        if emoji.id:
            try:
                embed.set_thumbnail(url=emoji.url)
            except: pass
        
        await log_channel.send(embed=embed)

    # ────────────────────────────────────────────────────────────────────────
    # Management Panel (UI)
    # ────────────────────────────────────────────────────────────────────────

    emoji_group = app_commands.Group(name="emoji", description="Manage Blocked Reactions")

    @emoji_group.command(name="panel", description="Open Management Panel")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def emoji_panel(self, interaction: Interaction):
        # We ensure cache is loaded before showing the panel
        await self._get_guild_cache(interaction.guild_id)
        # Create LayoutView (Components V2)
        view = EmojiPanelLayout(self, interaction.guild_id)
        # Note: LayoutView is a View, so we pass it as 'view'. 
        await interaction.response.send_message(embed=None, view=view, ephemeral=True)

    # ────────────────────────────────────────────────────────────────────────
    # Q&A System (Preserved)
    # ────────────────────────────────────────────────────────────────────────

    qna_group = app_commands.Group(name="qna", description="Manage Q&A")

    @qna_group.command(name="prompt", description="Post the Q&A Button")
    @app_commands.check(is_staff)
    async def qna_prompt(self, interaction: Interaction):
        embed = discord.Embed(
            title="Ask the Publisher",
            description="Click below to submit a question to the publisher anonymously.",
            color=discord.Color.green()
        )
        await interaction.channel.send(embed=embed, view=self.QnaButtonView(self))
        await interaction.response.send_message("Posted.", ephemeral=True)

    @qna_group.command(name="fix", description="Re-attach view to existing message")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(message_id="Message ID to fix", channel="Channel containing message")
    async def qna_fix(self, interaction: Interaction, message_id: str, channel: discord.TextChannel):
        try:
            msg = await channel.fetch_message(int(message_id))
            await msg.edit(view=self.QnaButtonView(self))
            await interaction.response.send_message("✅ Fixed.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

    @qna_group.command(name="export", description="Export Q&A submissions to Excel")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def qna_export(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        
        try:
            async with aiosqlite.connect(DB_PATH) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute("SELECT * FROM qna_submissions ORDER BY timestamp DESC") as cursor:
                    rows = await cursor.fetchall()
            
            if not rows:
                return await interaction.followup.send("No submissions found.", ephemeral=True)

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "QnA Submissions"
            ws.append(["Priority", "Date", "Display Name", "Username", "User ID", "Question"])

            # Process rows to calculate priority
            processed_data = []
            priority_roles = {1054385309141454909, 1054385316993191986}

            for row in rows:
                user_id = row['user_id']
                timestamp = row['timestamp']
                question = row['question_text'] or "N/A"
                
                # Fetch member to check roles
                guild = interaction.guild
                member = None
                if guild:
                    try:
                        member = guild.get_member(user_id) or await guild.fetch_member(user_id)
                    except discord.NotFound:
                        member = None
                
                priority_score = 0
                username = "Unknown"
                display_name = "Unknown"

                if member:
                    username = member.name
                    display_name = member.display_name
                    
                    # Calculate Priority
                    # Check how many priority roles they have
                    role_ids = {r.id for r in member.roles}
                    matches = len(role_ids.intersection(priority_roles))
                    
                    if matches == 2:
                        priority_score = 2
                    elif matches == 1:
                        priority_score = 1
                else:
                    # Fallback if member left
                    user = None
                    try:
                        user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
                    except discord.NotFound:
                        user = None
                    
                    if user:
                        username = user.name
                        display_name = user.display_name
                
                processed_data.append({
                    "priority": priority_score,
                    "timestamp": timestamp,
                    "display_name": display_name,
                    "username": username,
                    "user_id": user_id,
                    "question": question
                })

            # Sort: Priority High->Low, then by Date (Preserve original order or Descending)
            # Assuming older questions/newest questions sort? The DB query was ORDER BY timestamp DESC
            # We stable sort by priority
            processed_data.sort(key=lambda x: x['priority'], reverse=True)

            for data in processed_data:
                p_text = "Standard"
                if data['priority'] == 2: p_text = "High (Both)"
                elif data['priority'] == 1: p_text = "Medium (One)"
                
                ws.append([p_text, data['timestamp'], data['display_name'], data['username'], data['user_id'], data['question']])

            # Save to buffer
            buffer = io.BytesIO()
            wb.save(buffer)
            buffer.seek(0)
            
            file = discord.File(buffer, filename=f"qna_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx")
            await interaction.followup.send("✅ Export complete:", file=file, ephemeral=True)
            
        except Exception as e:
            await interaction.followup.send(f"❌ Export failed: {e}", ephemeral=True)


    class QnaButtonView(View):
        def __init__(self, cog):
            super().__init__(timeout=None)
            self.cog = cog

        @discord.ui.button(label="Ask the Publisher", style=ButtonStyle.primary, custom_id="qna_submit")
        async def submit(self, interaction: Interaction, button: Button):
            # Check if user has already submitted for this message
            async with aiosqlite.connect(DB_PATH) as db:
                async with db.execute("SELECT 1 FROM qna_submissions WHERE user_id=? AND message_id=?", (interaction.user.id, interaction.message.id)) as cursor:
                    if await cursor.fetchone():
                        return await interaction.response.send_message("❌ You have already asked a question for this session. You can only ask once!", ephemeral=True)

            # No Cooldown - Strict "Once per session" rule applies via DB check
            await interaction.response.send_modal(self.cog.QnaSubmitModal(self.cog, interaction.message.id))

    class QnaSubmitModal(Modal):
        def __init__(self, cog, message_id: int):
            super().__init__(title="Ask the Publisher")
            self.cog = cog
            self.message_id = message_id
            self.q = TextInput(label="Question", style=TextStyle.paragraph, max_length=1000)
            self.add_item(self.q)

        async def on_submit(self, interaction: Interaction):
            await interaction.response.defer(ephemeral=True)

            # Double check (race condition prevention)
            async with aiosqlite.connect(DB_PATH) as db:
                async with db.execute("SELECT 1 FROM qna_submissions WHERE user_id=? AND message_id=?", (interaction.user.id, self.message_id)) as cursor:
                     if await cursor.fetchone():
                        return await interaction.followup.send("❌ You have already asked a question for this session.", ephemeral=True)

            content = self.q.value
            target_channel = self.cog.bot.get_channel(QNA_CHANNEL_ID)
            if not target_channel:
                return await interaction.followup.send("❌ Target channel not found.", ephemeral=True)

            # Rich Embed
            embed = discord.Embed(color=0xffaa00, timestamp=datetime.now(timezone.utc))
            embed.set_author(name=f"New Question from {interaction.user.display_name}", icon_url=interaction.user.display_avatar.url)
            embed.set_thumbnail(url=interaction.user.display_avatar.url)

            embed.add_field(name="❓ Question", value=content, inline=False)
            embed.add_field(name="👤 Submitter", value=f"{interaction.user.mention} (`{interaction.user.id}`)", inline=False)

            embed.set_footer(text=f"User ID: {interaction.user.id}")

            await target_channel.send(embed=embed)
            self.cog._qna_last_submission[interaction.user.id] = datetime.now(timezone.utc)

            # Record submission to DB
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute("INSERT OR IGNORE INTO qna_submissions (user_id, message_id, timestamp, question_text) VALUES (?, ?, ?, ?)",
                                 (interaction.user.id, self.message_id, datetime.now(timezone.utc).isoformat(), content))
                await db.commit()

            await interaction.followup.send("✅ Question sent!", ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(ReactionFilterCog(bot))