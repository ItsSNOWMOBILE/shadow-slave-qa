import math
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Set

import discord
from discord import app_commands, Interaction, ButtonStyle
from discord.ext import commands
from discord.ui import View, Select, Button, LayoutView, Container, Section, TextDisplay, ActionRow, Separator

# ============================================================================
# CONFIGURATION
# ============================================================================
HELP_COLOR = discord.Color.blurple()
COMMANDS_PER_PAGE = 8
DEFAULT_EPHEMERAL = True

# Category Definitions
CATEGORIES: List[str] = [
    "Moderation", "Staff Tools", "Admin", "Access Control", "Economy", 
    "Games", "RPG", "Webnovel", "Media", "Utilities", "Community", "Support", "Meta", "Other"
]

# Categories that require specific permissions to view
# Maps category -> list of role keys (from config) that can see it
# Users with Administrator permission always see all
RESTRICTED_CATEGORIES: Dict[str, List[str]] = {
    "Admin": ["bot_owner"],  # Only bot owner
    "Staff Tools": ["eman", "mod", "mod2", "senior_staff", "specialist", "ticket_master", "ticketmaster_trial"],
    "Moderation": ["eman", "mod", "mod2", "senior_staff", "specialist", "ticket_master", 
                   "fanart_mod", "reddit_mod", "fanart_mod_trial", "ticketmaster_trial", "mod_trial", "reddit_trial"],
    "Access Control": ["eman", "senior_staff"],
}

# Explicit Command -> Category Mapping
CATEGORY_EXACT: Dict[str, str] = {
    # ─────────────────────────────────────────────────────────────────
    # Moderation
    # ─────────────────────────────────────────────────────────────────
    "report": "Moderation", "blacklist": "Moderation", "del": "Moderation",
    "nick": "Moderation", "note": "Moderation", "warn": "Moderation",
    "flag": "Moderation", "fban": "Moderation", "whitelist": "Moderation",
    "link": "Moderation", "nsfw": "Moderation", "emoji": "Moderation",
    "qna": "Moderation",
    
    # ─────────────────────────────────────────────────────────────────
    # Staff Tools
    # ─────────────────────────────────────────────────────────────────
    "assign": "Staff Tools", "dm": "Staff Tools", "nomination_panel": "Staff Tools",
    "back2ss": "Staff Tools", "user": "Staff Tools", "find": "Staff Tools",
    "ping": "Staff Tools", "force": "Staff Tools",
    
    # ─────────────────────────────────────────────────────────────────
    # Admin
    # ─────────────────────────────────────────────────────────────────
    "aicheck": "Admin", "maintenance": "Admin", "sudo": "Admin",
    "restart": "Admin", "reload_cog": "Admin", "system": "Admin", "role": "Admin",
    
    # ─────────────────────────────────────────────────────────────────
    # Access Control
    # ─────────────────────────────────────────────────────────────────
    "addwhitelist": "Access Control", "removewhitelist": "Access Control",
    "viewwhitelist": "Access Control", "setallowed": "Access Control",
    
    # ─────────────────────────────────────────────────────────────────
    # Economy
    # ─────────────────────────────────────────────────────────────────
    "balance": "Economy", "coin": "Economy", "daily": "Economy",
    "give": "Economy", "leaderboard": "Economy", "reputation": "Economy", 
    "shop": "Economy", "credits": "Economy", "gamble": "Economy",
    
    # ─────────────────────────────────────────────────────────────────
    # RPG (Spell Game)
    # ─────────────────────────────────────────────────────────────────
    "inventory": "RPG", "equip": "RPG", "profile": "RPG", "rank": "RPG",
    "modifylevel": "RPG", "modifyxp": "RPG", "contracts": "RPG", "xp": "RPG",
    "level": "RPG", "start": "RPG", "mordret": "RPG", "dream": "RPG",
    "nightmare": "RPG", "shore": "RPG", "fs": "RPG", "timephase": "RPG", 
    "saturate": "RPG", "echo": "RPG", "memory": "RPG", "duel": "RPG",
    
    # ─────────────────────────────────────────────────────────────────
    # Webnovel/Summary
    # ─────────────────────────────────────────────────────────────────
    "chapter": "Webnovel", "summary": "Webnovel",
    
    # ─────────────────────────────────────────────────────────────────
    # Games
    # ─────────────────────────────────────────────────────────────────
    "allin": "Games", "rps": "Games", "snake": "Games",
    "tto": "Games", "ships": "Games", "blackjack": "Games",
    
    # ─────────────────────────────────────────────────────────────────
    # Media / Fanart
    # ─────────────────────────────────────────────────────────────────
    "avatar": "Media", "image": "Media", "edit_fanart": "Media", 
    "fanart": "Media",
    
    # ─────────────────────────────────────────────────────────────────
    # Utilities
    # ─────────────────────────────────────────────────────────────────
    "translate": "Utilities", "define": "Utilities",
    "search": "Utilities", "server": "Utilities",
    "rule": "Utilities", "topic": "Utilities",
    
    # ─────────────────────────────────────────────────────────────────
    # Community & Support
    # ─────────────────────────────────────────────────────────────────
    "giveaway": "Community", "suggest": "Community", "ticket": "Support",
    
    # ─────────────────────────────────────────────────────────────────
    # Meta / Help
    # ─────────────────────────────────────────────────────────────────
    "help": "Meta", "guide": "Meta",
}

# Prefix Mapping (e.g. 'blackjack play' -> 'Games')
CATEGORY_PREFIX: Dict[str, str] = {
    "blackjack": "Games",
    "echo": "RPG",
    "memory": "RPG",
    "dream": "RPG",
    "shore": "RPG",
    "fs": "RPG",
    "mordret": "RPG",
    "shop": "Economy",
    "credits": "Economy",
    "gamble": "Games",
    "summary": "Webnovel",
    "chapter": "Webnovel",
    "ticket": "Support",
    "giveaway": "Community",
    "fanart": "Media",
    "emoji": "Moderation",
    "qna": "Moderation",
    "nsfw": "Moderation",
    "link": "Moderation",
    "nick": "Moderation",
    "flag": "Moderation",
    "user": "Staff Tools",
    "find": "Staff Tools",
    "system": "Admin",
    "role": "Admin",
    "xp": "RPG",
    "level": "RPG",
    "server": "Admin",
}

# ============================================================================
# DATA MODEL & HELPERS
# ============================================================================

@dataclass
class CmdInfo:
    name: str
    description: str
    command_id: Optional[int] = None
    category: str = "Other"
    full_qualified: Optional[str] = None

    @property
    def mention(self) -> str:
        """Returns clickable command mention or codeblock fallback."""
        base = self.full_qualified or self.name
        if self.command_id:
            return f"</{base}:{self.command_id}>"
        return f"`/{base}`"

def _normalize(name: str) -> str:
    return name.strip().lstrip("/").lower().replace(" ", "_")

def chunked(seq: List[CmdInfo], size: int) -> Iterable[List[CmdInfo]]:
    for i in range(0, len(seq), size):
        yield seq[i : i + size]

def infer_category(command_name: str, cog_name: Optional[str]) -> str:
    base = _normalize(command_name)
    
    # 1. Exact Match
    if base in CATEGORY_EXACT:
        return CATEGORY_EXACT[base]

    # 2. Prefix Match
    for prefix, cat in CATEGORY_PREFIX.items():
        if base == prefix or base.startswith(prefix + " "):
            return cat

    # 3. Cog Fallback or Default
    return cog_name or "Other"

def can_view_category(category: str, user: discord.Member, bot: commands.Bot) -> bool:
    """Check if a user can view commands in a restricted category."""
    # Unrestricted categories are visible to all
    if category not in RESTRICTED_CATEGORIES:
        return True
    
    # Admins see everything
    if hasattr(user, "guild_permissions") and user.guild_permissions.administrator:
        return True
    
    # Bot owner sees everything
    if user.id == bot.owner_id:
        return True
    
    # Check required roles
    required_keys = RESTRICTED_CATEGORIES[category]
    
    # Special case for bot_owner only
    if required_keys == ["bot_owner"]:
        return False  # Already checked above
    
    # Import here to avoid circular imports
    from helpers import get_role_id
    
    user_role_ids = {r.id for r in getattr(user, "roles", [])}
    for key in required_keys:
        role_id = get_role_id(key)
        if role_id and role_id in user_role_ids:
            return True
    
    return False

def filter_commands_for_user(cmds: List[CmdInfo], user: discord.Member, bot: commands.Bot) -> List[CmdInfo]:
    """Filter commands list to only show what the user can access."""
    return [c for c in cmds if can_view_category(c.category, user, bot)]

async def collect_commands(bot: commands.Bot) -> List[CmdInfo]:
    """Collects application commands from Discord.py's internal tree."""
    results: List[CmdInfo] = []
    
    for cmd in bot.tree.walk_commands():
        if isinstance(cmd, app_commands.Command):
            # It's a command
            full_name = cmd.qualified_name
            cat = infer_category(full_name, getattr(cmd.binding, "__class__", None).__name__ if cmd.binding else None)
            
            # Note: cmd.id is not available on definition objects unless we fetch from API
            # For now, we wont use ID in mention unless we fetch.
            
            results.append(CmdInfo(
                name=cmd.name,
                description=cmd.description,
                command_id=None,
                category=cat,
                full_qualified=full_name
            ))
        elif isinstance(cmd, app_commands.Group):
            # Groups are containers
            pass
            
    return results

# ============================================================================
# UI COMPONENTS
# ============================================================================

class HelpLayout(LayoutView):
    def __init__(self, author: discord.User, by_category: Dict[str, List[CmdInfo]]):
        super().__init__(timeout=180)
        self.author = author
        self.by_category = by_category
        
        # Sort categories
        known_cats = [c for c in CATEGORIES if c in by_category]
        unknown_cats = [c for c in by_category.keys() if c not in CATEGORIES]
        self.category_names = known_cats + sorted(unknown_cats)
        
        self.current_cat = self.category_names[0] if self.category_names else "Other"
        self.current_page = 0
        
        self.update_content()

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("❌ This menu is not for you.", ephemeral=True)
            return False
        return True

    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)

    def build_container(self) -> Container:
        container = Container(accent_color=HELP_COLOR)
        
        # Header
        container.add_item(TextDisplay(f"# 📚 Help: {self.current_cat}"))
        
        # Category Select
        if self.category_names:
            options = [
                discord.SelectOption(
                    label=c, 
                    default=(c == self.current_cat),
                    emoji="📂"
                ) for c in self.category_names
            ]
            # Max 25 options limit check?
            if len(options) > 25: options = options[:25]
            
            sel = Select(placeholder="Select Category...", min_values=1, max_values=1, options=options, custom_id="help_cat_select")
            sel.callback = self.cat_callback
            container.add_item(ActionRow(sel))
        
        container.add_item(Separator())
        
        # Commands
        cmds = self.by_category.get(self.current_cat, [])
        total_pages = max(1, math.ceil(len(cmds) / COMMANDS_PER_PAGE))
        
        start = self.current_page * COMMANDS_PER_PAGE
        end = start + COMMANDS_PER_PAGE
        visible = cmds[start:end]
        
        if not visible:
            container.add_item(TextDisplay("*No commands found.*"))
        
        for c in visible:
            # Use TextDisplay to avoid Section's accessory requirement
            container.add_item(TextDisplay(
                f"**{c.mention}**\n{c.description or 'No description.'}"
            ))

        # Pagination Buttons
        row = ActionRow()
        prev_btn = Button(label="◀️", disabled=(self.current_page == 0))
        prev_btn.callback = self.prev_cb
        
        indicator = Button(label=f"{self.current_page + 1}/{total_pages}", disabled=True, style=ButtonStyle.secondary)
        
        next_btn = Button(label="▶️", disabled=(self.current_page >= total_pages - 1))
        next_btn.callback = self.next_cb
        
        row.add_item(prev_btn)
        row.add_item(indicator)
        row.add_item(next_btn)
        
        container.add_item(row)
        
        return container

    async def cat_callback(self, interaction: Interaction):
        val = interaction.data["values"][0]
        self.current_cat = val
        self.current_page = 0
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def prev_cb(self, interaction: Interaction):
        if self.current_page > 0:
            self.current_page -= 1
            self.update_content()
            await interaction.response.edit_message(view=self)

    async def next_cb(self, interaction: Interaction):
        cmds = self.by_category.get(self.current_cat, [])
        total = math.ceil(len(cmds) / COMMANDS_PER_PAGE)
        if self.current_page < total - 1:
            self.current_page += 1
            self.update_content()
            await interaction.response.edit_message(view=self)

# ============================================================================
# COGS
# ============================================================================

class HelpCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cmds_cache: List[CmdInfo] = []

    @commands.Cog.listener()
    async def on_ready(self):
        """Cache commands when bot is ready."""
        self.cmds_cache = await collect_commands(self.bot)

    async def _get_commands(self) -> List[CmdInfo]:
        """Lazy load commands if cache is empty."""
        if not self.cmds_cache:
            self.cmds_cache = await collect_commands(self.bot)
        return self.cmds_cache

    @app_commands.command(name="help", description="Browse commands or search for a specific one.")
    @app_commands.describe(query="Search for a specific command", ephemeral="Show only to you?")
    async def help(
        self,
        interaction: Interaction,
        query: str = None,
        ephemeral: bool = DEFAULT_EPHEMERAL
    ):
        await interaction.response.defer(ephemeral=ephemeral)
        
        all_cmds = await self._get_commands()
        
        # Filter commands based on user permissions
        cmds = filter_commands_for_user(all_cmds, interaction.user, self.bot)
        
        # 1. Specific Command Query
        if query:
            target = _normalize(query)
            # Search in filtered list first, then all (for "not found" vs "no permission")
            found = next((c for c in cmds if _normalize(c.full_qualified) == target or _normalize(c.name) == target), None)
            
            if found:
                embed = discord.Embed(title=f"🔎 Command: {found.full_qualified}", color=HELP_COLOR)
                embed.add_field(name="Syntax", value=found.mention, inline=False)
                embed.add_field(name="Description", value=found.description, inline=False)
                embed.add_field(name="Category", value=found.category, inline=True)
                return await interaction.followup.send(embed=embed)
            else:
                # Check if it exists but user can't see it
                exists_but_hidden = next((c for c in all_cmds if _normalize(c.full_qualified) == target or _normalize(c.name) == target), None)
                if exists_but_hidden:
                    return await interaction.followup.send("🔒 You don't have permission to view this command.", ephemeral=True)
                return await interaction.followup.send("❌ Command not found.", ephemeral=True)

        # 2. General Menu
        # Group by category (only categories user can see)
        by_category = {}
        for c in cmds:
            by_category.setdefault(c.category, []).append(c)
        
        # Sort commands alphabetically within categories
        for cat_list in by_category.values():
            cat_list.sort(key=lambda x: x.full_qualified)

        view = HelpLayout(interaction.user, by_category)
        await interaction.followup.send(view=view)

    @help.autocomplete("query")
    async def help_autocomplete(self, interaction: Interaction, current: str):
        cmds = await self._get_commands()
        
        val = current.lower()
        matches = [c.full_qualified for c in cmds if val in c.full_qualified.lower()]
        
        return [app_commands.Choice(name=m, value=m) for m in matches[:25]]


class GuideCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="guide", description="View Server Guides")
    async def guide(self, interaction: Interaction):
        embed = discord.Embed(title="📜 Server Guide", color=discord.Color.gold())
        embed.description = "Welcome! Here are some useful links and resources."
        
        embed.add_field(name="Getting Started", value="Check <#982236134807576627> for rules.", inline=False)
        embed.add_field(name="Roles", value="Use `/role` to view role options.", inline=False)
        embed.add_field(name="Support", value="Open a ticket in <#1274120811434737726>.", inline=False)
        
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(HelpCommand(bot))
    await bot.add_cog(GuideCog(bot))