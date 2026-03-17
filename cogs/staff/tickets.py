# ticket_cog_v2_core.py — Core, efficient ticket system for discord.py 2.0+
# --------------------------------------------------------------
# Features
# - Async DB with aiosqlite
# - Ticket types (General, Admin, Art)
# - Admin mirroring with loop guard
# - Attachment offloading to a storage channel
# - HTML transcript generation (optional GitHub upload)
# - Slash commands: /ticket panel, /ticket close, /ticket pleasewait
# - Persistent CreateTicketView & CloseTicketView
# -------------------------------------------------------------- 

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional
from io import StringIO

import aiosqlite
import discord
from discord import Interaction, TextStyle, app_commands, ButtonStyle
from discord.ext import commands
from helpers import async_retry
from discord.ui import Button, Modal, TextInput, View, LayoutView, Container, Section, TextDisplay, ActionRow, Separator

# =====================
# Components V2 Views
# =====================

class TicketPanelLayout(LayoutView):
    def __init__(self, cog: 'TicketCog'):
        super().__init__(timeout=None) # Persistent
        self.cog = cog
        self.update_content()
    
    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)
        
    def build_container(self) -> Container:
        container = Container(accent_color=discord.Color.green())
        
        container.add_item(TextDisplay("# 🎟️ Support Center\nSelect a ticket type below to get started."))
        
        # General Ticket
        btn_gen = Button(label="Open Ticket", style=ButtonStyle.success, custom_id="create_ticket_general", emoji="🎫")
        btn_gen.callback = self.create_callback
        container.add_item(Section(
            "**General Support**\nQuestions, role requests, bugs, or general help.",
            accessory=btn_gen
        ))
        
        # Art Ticket
        btn_art = Button(label="Open Ticket", style=ButtonStyle.primary, custom_id="create_ticket_art", emoji="🎨")
        btn_art.callback = self.create_callback
        container.add_item(Section(
            "**Art & Commissions**\nArt verification, or art channel help.",
            accessory=btn_art
        ))
        
        # Admin Ticket
        btn_adm = Button(label="Open Ticket", style=ButtonStyle.danger, custom_id="create_ticket_admin", emoji="🛡️")
        btn_adm.callback = self.create_callback
        container.add_item(Section(
            "**Admin / Appeals**\nBan appeals, sensitive reports, or urgent moderation issues.",
            accessory=btn_adm
        ))
        
        return container

    async def create_callback(self, interaction: Interaction):
        cid = interaction.data.get("custom_id", "")
        if "general" in cid: ttype = TicketType.GENERAL
        elif "art" in cid: ttype = TicketType.ART
        elif "admin" in cid: ttype = TicketType.ADMIN
        else: return
        
        if await self.cog.db.has_open_ticket(interaction.user.id):
            return await interaction.response.send_message("You already have an open ticket.", ephemeral=True)

        await interaction.response.send_modal(CreateTicketModal(self.cog, ttype))

class CreateTicketModal(Modal):
    def __init__(self, cog, ttype: TicketType):
        super().__init__(title=f"Open {ttype.value} Ticket")
        self.cog = cog
        self.ttype = ttype
        self.desc = TextInput(label="Description", style=TextStyle.paragraph, placeholder="Describe your issue...", max_length=1000)
        self.add_item(self.desc)

    async def on_submit(self, interaction: Interaction):
        await self.cog.create_ticket(interaction, interaction.user, self.desc.value, self.ttype)

class TicketDashboardLayout(LayoutView):
    """
    The persistent view inside a ticket (Staff Dashboard).
    Replaces CloseTicketView and the Welcome Embed.
    """
    def __init__(self, cog: 'TicketCog', history: List[Dict[str, Any]], description: str, thread_id: int, ticket_number: int, user: discord.User, ttype: TicketType):
        super().__init__(timeout=None)
        self.cog = cog
        self.history = history
        self.description = description
        self.thread_id = thread_id
        self.ticket_number = ticket_number
        self.user = user
        self.ttype = ttype
        
        self.update_content()

    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)

    def build_container(self) -> Container:
        # Determine color based on type
        color = self.cog._ticket_color(self.ttype)
        container = Container(accent_color=color)
        
        # Header (Replaces Embed Title/Author)
        header_text = f"# {self.ttype.value} Ticket #{self.ticket_number}\n**User:** {self.user.mention} ({self.user.name})"
        container.add_item(TextDisplay(header_text))
        
        # Issue Description + Close Button
        close_btn = Button(label="Close Ticket", style=ButtonStyle.danger, emoji="🔒", custom_id=f"ticket_close:{self.thread_id}")
        
        container.add_item(Section(
            f"**Issue Description**\n{self.description}",
            accessory=close_btn
        ))

        # Special warnings based on type
        if self.ttype == TicketType.ADMIN:
             container.add_item(TextDisplay("⚠️ **Admin Ticket:** Handled with additional privacy measures."))
        elif self.ttype == TicketType.ART:
             container.add_item(TextDisplay("🎨 **Art Ticket:** Please insure you have read the requirements."))

        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        
        # History
        container.add_item(TextDisplay("**Previous Tickets**"))
        
        if not self.history:
            container.add_item(TextDisplay("*No previous tickets found.*"))
        else:
            # Show last 3 tickets
            gid = self.cog.cfg.main_guild_id
            for row in self.history[:3]:
                ts = row['created_at']
                t_type = row.get('ticket_type', 'Ticket')
                t_num = row['ticket_number']
                
                header = f"**#{t_num}** ({t_type}) - {ts}"
                
                # Link to log if available
                acc = None
                log_id = row.get("log_message_id")
                if log_id:
                    chan_id = self.cog.cfg.admin_logs_channel_id if t_type == "Admin" else self.cog.cfg.ticket_logs_channel_id
                    url = f"https://discord.com/channels/{gid}/{chan_id}/{log_id}"
                    acc = Button(label="View Log", url=url, style=ButtonStyle.link)
                else:
                    # Provide disabled button so Section doesn't crash
                    acc = Button(label="No Log", disabled=True, style=ButtonStyle.secondary)
                
                container.add_item(Section(header, accessory=acc))

        return container

try:
    from github import Github, GithubException  # optional
except Exception:  # pragma: no cover
    Github = None
    GithubException = Exception

# If you already have this helper in your project, keep it imported.
# Ensure your helper 'is_staff' accepts (interaction: discord.Interaction)
try:
    from helpers import * # noqa: F401,F403
except Exception:
    # Fallback if helpers missing
    def is_staff(interaction: Interaction) -> bool:
        return interaction.user.guild_permissions.manage_messages

try:
    from cogs.utils.transcript_renderer import TranscriptRenderer
except ImportError:
    TranscriptRenderer = None

from core.database import DatabaseManager

# =====================
# =====================

logger = logging.getLogger(__name__)

FORWARDED_MARKER = "\u2063"  # invisible char to guard against mirror loops

# =====================
# Configuration
# =====================

class TicketType(str, Enum):
    GENERAL = "General"
    ADMIN = "Admin"
    ART = "Art"

@dataclass
class TicketConfig:
    main_guild_id: int = 982182985862377522
    ticket_logs_channel_id: int = 1274127675706839193
    admin_logs_channel_id: int = 1299506206658002954
    attachment_storage_channel_id: int = 1300248365237403668
    admin_mirror_channel_id: int = 1299506206658002954

    role_general_ticket: int = 1301644329231581235
    role_art_team: int = 1331118442232807437
    role_admin: int = 982552003043553280
    role_senior_staff: int = 1309609540299522048
    role_owner: int = 982593948482670592
    role_architect: int = 1270097330934386791
    role_ticketmaster: int = 1274135005886414848
    role_mod_primary: int = 982992302651899934      # NEW: Mod role (primary)
    role_mod_secondary: int = 1312129330406752288   # NEW: Mod role (secondary)
    role_mod_trial: int = 1434691298152939681
    role_art_trial: int = 1434692981306425445
    role_ticketmaster_trial: int = 1434690201455956009
    role_eman: int = 1309609594397655090
    role_reddit_team: int = 1127585799433633862
    role_reddit_trial: int = 1434703819765190838

    github_token: Optional[str] = None
    github_repo: str = "itssnowmobile/The-Spell"
    transcript_folder: str = "transcripts"

    please_wait_audio_path: str = "please_wait.mp3"
    colorize_usernames: bool = True  # NEW: enable coloring usernames with top role color in transcripts

    @classmethod
    async def load(cls) -> "TicketConfig":
        try:
            with open("config.json", "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            raw = {}
        return cls(
            main_guild_id=raw.get("main_guild_id", cls.main_guild_id),
            ticket_logs_channel_id=raw.get("ticket_logs_channel_id", cls.ticket_logs_channel_id),
            admin_logs_channel_id=raw.get("admin_logs_channel_id", cls.admin_logs_channel_id),
            attachment_storage_channel_id=raw.get("attachment_storage_channel_id", cls.attachment_storage_channel_id),
            admin_mirror_channel_id=raw.get("admin_mirror_channel_id", cls.admin_mirror_channel_id),
            role_general_ticket=raw.get("role_general_ticket", cls.role_general_ticket),
            role_art_team=raw.get("role_art_team", cls.role_art_team),
            role_admin=raw.get("role_admin", cls.role_admin),
            role_senior_staff=raw.get("role_senior_staff", cls.role_senior_staff),
            role_owner=raw.get("role_owner", cls.role_owner),
            role_architect=raw.get("role_architect", cls.role_architect),
            role_ticketmaster=raw.get("role_ticketmaster", cls.role_ticketmaster),
            role_mod_primary=raw.get("role_mod_primary", cls.role_mod_primary),
            role_mod_secondary=raw.get("role_mod_secondary", cls.role_mod_secondary),
            role_mod_trial=raw.get("role_mod_trial", cls.role_mod_trial),
            role_art_trial=raw.get("role_art_trial", cls.role_art_trial),
            role_ticketmaster_trial=raw.get("role_ticketmaster_trial", cls.role_ticketmaster_trial),
            role_eman=raw.get("role_eman", cls.role_eman),
            role_reddit_team=raw.get("role_reddit_team", cls.role_reddit_team),
            role_reddit_trial=raw.get("role_reddit_trial", cls.role_reddit_trial),
            github_token=raw.get("github_token") or os.getenv("GITHUB_TOKEN"),
            github_repo=raw.get("github_repo", cls.github_repo),
            transcript_folder=raw.get("transcript_folder", cls.transcript_folder),
            please_wait_audio_path=raw.get("please_wait_audio_path", cls.please_wait_audio_path),
            colorize_usernames=raw.get("colorize_usernames", cls.colorize_usernames),
        )

# =====================
# Persistence (async)
# =====================

class TicketDB:
    def __init__(self, db_path: str = "data/tickets.db"):
        self.db = DatabaseManager(db_path)

    async def connect(self) -> None:
        await self.db.connect()
        await self._migrate()

    async def _migrate(self) -> None:
        await self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS ticket (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_number INTEGER UNIQUE,
                user_id INTEGER NOT NULL,
                thread_id INTEGER,
                mirrored_thread_id INTEGER,
                status TEXT NOT NULL CHECK(status IN ('open','closed')),
                log_message_id INTEGER,
                ticket_type TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                closed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS ticket_message (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL REFERENCES ticket(id) ON DELETE CASCADE,
                user_id INTEGER,
                message TEXT,
                timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
                attachment_url TEXT,
                embed_data TEXT,
                replied_message_id INTEGER,
                message_id INTEGER UNIQUE,
                content_type TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_msg_ticket_order ON ticket_message(ticket_id, id);
            CREATE INDEX IF NOT EXISTS idx_ticket_user ON ticket(user_id);
            CREATE INDEX IF NOT EXISTS idx_ticket_status ON ticket(status);
            CREATE INDEX IF NOT EXISTS idx_ticket_thread ON ticket(thread_id);
            CREATE INDEX IF NOT EXISTS idx_msg_ticket ON ticket_message(ticket_id);
            CREATE INDEX IF NOT EXISTS idx_msg_mid ON ticket_message(message_id);
            """
        )

    async def get_messages_for_ticket(self, ticket_id: int):
        return await self.db.fetchall(
            """
            SELECT id, user_id, message, timestamp, attachment_url, embed_data,
                replied_message_id, message_id, content_type
            FROM ticket_message
            WHERE ticket_id=?
            ORDER BY id ASC
            """,
            (ticket_id,),
        )


    async def get_next_ticket_number(self) -> int:
        if not self.db._pool:
            await self.db.connect()
        row = await self.db.fetchrow("SELECT IFNULL(MAX(ticket_number),0)+1 FROM ticket")
        return int(row[0] if row else 1)

    async def has_open_ticket(self, user_id: int) -> bool:
        row = await self.db.fetchrow(
            "SELECT 1 FROM ticket WHERE user_id=? AND status='open' LIMIT 1", (user_id,)
        )
        return row is not None

    async def create_ticket(self, ticket_number: int, user_id: int, thread_id: int, ticket_type: TicketType, mirrored_thread_id: Optional[int] = None) -> int:
        return await self.db.execute(
            """
            INSERT INTO ticket(ticket_number, user_id, thread_id, mirrored_thread_id, status, ticket_type)
            VALUES(?,?,?,?, 'open', ?)
            """,
            (ticket_number, user_id, thread_id, mirrored_thread_id, ticket_type.value),
        )

    async def get_ticket_by_thread(self, thread_id: int) -> Optional[aiosqlite.Row]:
        return await self.db.fetchrow(
            """
            SELECT id, user_id, thread_id, mirrored_thread_id, ticket_number, status, ticket_type
            FROM ticket
            WHERE thread_id = ? OR mirrored_thread_id = ?
            """,
            (thread_id, thread_id),
        )

    async def update_ticket_status(self, ticket_id: int, status: str) -> None:
        if status == "closed":
            await self.db.execute(
                "UPDATE ticket SET status=?, closed_at=CURRENT_TIMESTAMP WHERE id=?",
                (status, ticket_id),
            )
        else:
            await self.db.execute("UPDATE ticket SET status=? WHERE id=?", (status, ticket_id))

    async def update_log_message_id(self, ticket_id: int, log_message_id: int) -> None:
        await self.db.execute("UPDATE ticket SET log_message_id=? WHERE id=?", (log_message_id, ticket_id))

    async def get_previous_tickets(self, user_id: int) -> List[Dict[str, Any]]:
        rows = await self.db.fetchall(
            """
            SELECT id, ticket_number, log_message_id, created_at, ticket_type
            FROM ticket
            WHERE user_id=? AND status='closed'
            ORDER BY created_at DESC
            """,
            (user_id,),
        )
        return [
            {
                "id": r[0],
                "ticket_number": r[1],
                "log_message_id": r[2],
                "created_at": r[3],
                "ticket_type": r[4] or TicketType.GENERAL.value,
            }
            for r in rows
        ]

    async def log_message(self, ticket_id: int, user_id: int, content: str, attachment_url: Optional[str] = None, embed_data: Optional[Any] = None, replied_message_id: Optional[int] = None, message_id: Optional[int] = None, content_type: str = "text") -> int:
        embed_json = json.dumps(embed_data) if embed_data else None
        return await self.db.execute(
            """
            INSERT OR IGNORE INTO ticket_message(ticket_id, user_id, message, attachment_url, embed_data, replied_message_id, message_id, content_type)
            VALUES(?,?,?,?,?,?,?,?)
            """,
            (ticket_id, user_id, content, attachment_url, embed_json, replied_message_id, message_id, content_type),
        )

    async def update_attachment_url(self, discord_message_id: int, forwarded_url: str) -> None:
        await self.db.execute("UPDATE ticket_message SET attachment_url=? WHERE message_id=?", (forwarded_url, discord_message_id))

    async def get_attachment_url(self, discord_message_id: int) -> Optional[str]:
        row = await self.db.fetchrow("SELECT attachment_url FROM ticket_message WHERE message_id=?", (discord_message_id,))
        return row[0] if row and row[0] else None

# =====================
# Transcript Service
# =====================

class TranscriptService:
    def __init__(self, bot: commands.Bot, cfg: TicketConfig):
        self.bot = bot
        self.cfg = cfg
        if TranscriptRenderer:
            self.renderer = TranscriptRenderer()
        else:
            self.renderer = None
            logger.warning("TranscriptRenderer not available; transcripts will fail.")

    # Centralized role-to-badge mapping
    def _badge_labels(self, member: Optional[discord.Member]) -> List[str]:
        if not member or not self.cfg:
            return []
        
        member_role_ids = {r.id for r in member.roles}
        labels = []

        check_map = [
            ("role_owner", "Owner"),
            ("role_ticketmaster", "Ticketmaster"),
            ("role_ticketmaster_trial", "Trial Ticketmaster"),
            ("role_admin", "Admin"),
            ("role_senior_staff", "Senior Mod"),
            ("role_architect", "Architect"),
            ("role_reddit_team", "Reddit Team"),
            ("role_reddit_trial", "Reddit Trial"),
        ]
        
        for attr, label in check_map:
            rid = getattr(self.cfg, attr, None)
            if rid and rid in member_role_ids:
                labels.append(label)

        # Multi-role checks
        mod_roles = [self.cfg.role_mod_primary, self.cfg.role_mod_secondary, self.cfg.role_mod_trial]
        if any(r in member_role_ids for r in mod_roles if r):
            labels.append("Mod")

        art_roles = [self.cfg.role_art_team, self.cfg.role_art_trial]
        if any(r in member_role_ids for r in art_roles if r):
            labels.append("Fan Art Mod")

        return labels

    async def generate(self, thread: discord.Thread, ticket_number: int, ticket_type: TicketType) -> tuple[Optional[str], str]:
        """
        Fast path: build transcript from our ticket_message table.
        Fallback: If DB returns nothing (legacy tickets), fetch Discord history.
        """
        if not self.renderer:
            return None, "Transcript renderer not available."

        tcog = self.bot.get_cog("TicketCog")
        if not tcog:
            return None, "Ticket system not ready."

        row = await tcog.db.get_ticket_by_thread(thread.id)  # type: ignore
        if not row:
            return None, "Not a recognized ticket thread."
        ticket_id = int(row["id"])

        db_rows = await tcog.db.get_messages_for_ticket(ticket_id)  # type: ignore
        if not db_rows:
            return await self._generate_from_discord_history(thread, ticket_number, ticket_type)

        # Preload unique users (few calls total)
        uid_set = {int(r["user_id"]) for r in db_rows if r["user_id"]}
        users_map: Dict[int, discord.User] = {}
        tasks = [self.bot.fetch_user(uid) for uid in uid_set]
        for t in asyncio.as_completed(tasks):
            try:
                u = await t
                users_map[u.id] = u
            except Exception as e:
                logger.debug(f"Failed to fetch user {uid}: {e}")

        # ---- NEW: fetch members to derive role tags
        guild = self.bot.get_guild(self.cfg.main_guild_id)
        member_map: Dict[int, discord.Member] = {}
        if guild:
            member_tasks = [guild.fetch_member(uid) for uid in uid_set]
            for t in asyncio.as_completed(member_tasks):
                try:
                    m = await t
                    member_map[m.id] = m
                except Exception as e:
                    logger.debug(f"Failed to fetch member: {e}")

        # local closure replaced by unified helper
        def labels_for(uid: int) -> List[str]:
            return self._badge_labels(member_map.get(uid))

        # Build HTML
        out = StringIO()
        # DELEGATION FIX: use self.renderer
        out.write(self.renderer.render_header(thread.name, ticket_number, ticket_type.value))

        message_lookup: Dict[int, Dict[str, Any]] = {}
        preview_lines: List[str] = []

        for i, r in enumerate(db_rows):
            uid = int(r["user_id"]) if r["user_id"] is not None else 0
            user = users_map.get(uid)
            display_name = (user.global_name or user.name) if user else f"User {uid}"
            try:
                avatar_url = user.display_avatar.url if user else "https://cdn.discordapp.com/embed/avatars/0.png"
            except Exception:
                avatar_url = "https://cdn.discordapp.com/embed/avatars/0.png"

            content = r["message"] or ""
            ts = r["timestamp"] or dt.datetime.now().isoformat()
            attach_url = r["attachment_url"]
            embed_data = None
            if r["embed_data"]:
                try:
                    embed_data = json.loads(r["embed_data"])
                except Exception as e:
                    logger.warning(f"JSON embed load error: {e}")
                    embed_data = None

            replied = message_lookup.get(int(r["replied_message_id"])) if r["replied_message_id"] else None

            # ---- NEW: compute badges and pass them through
            badges = labels_for(uid)

            # Username color (optional)
            username_color = None
            if self.cfg.colorize_usernames and uid in member_map:
                try:
                    role_color = member_map[uid].top_role.color
                    if role_color and role_color.value != 0:
                        username_color = f"#{role_color.value:06x}"
                except Exception:
                    username_color = None

            out.write(
                # DELEGATION FIX: use self.renderer
                self.renderer.format_message(
                    display_name=display_name,
                    avatar_url=avatar_url,
                    content=content,
                    timestamp=ts,
                    attachment_url=attach_url,
                    embed_data=embed_data,
                    replied=replied,
                    badges=badges,
                    username_color=username_color,
                )
            )

            message_lookup[int(r["message_id"] or 0)] = {
                "display_name": display_name,
                "content": content,
                "timestamp": ts,
                "attachment_url": attach_url,
            }

            if i < 5:
                s = content.strip()
                if len(s) > 75:
                    s = s[:72] + "..."
                preview_lines.append(f"**{display_name}**: {s}")

        # DELEGATION FIX: use self.renderer
        out.write(self.renderer.render_footer())
        html_content = out.getvalue()

        url = await self._upload_to_github(f"transcript_{thread.id}.html", html_content)
        return url, "\n".join(preview_lines)


    async def _generate_from_discord_history(self, thread: discord.Thread, ticket_number: int, ticket_type: TicketType):
        try:
            messages = [m async for m in thread.history(limit=None, oldest_first=True)]
        except Exception as e:
            logger.error(f"History fetch error: {e}")
            return None, "Failed to fetch transcript."

        preview: List[str] = []
        html_content = self.renderer.render_header(thread.name, ticket_number, ticket_type.value)
        cache: Dict[int, Dict[str, Any]] = {}
        guild = self.bot.get_guild(self.cfg.main_guild_id)
        for i, msg in enumerate(messages):
            try:
                dn = msg.author.display_name
                avatar_url = (
                    msg.author.display_avatar.url if hasattr(msg.author, "display_avatar") else (
                        msg.author.avatar.url if getattr(msg.author, "avatar", None) else "https://cdn.discordapp.com/embed/avatars/0.png"
                    )
                )
            except Exception:
                dn = f"Unknown User ({getattr(msg.author,'id','?')})"
                avatar_url = "https://cdn.discordapp.com/embed/avatars/0.png"

            replied = cache.get(getattr(msg.reference, "message_id", 0)) if msg.reference else None

            attachment_url: Optional[str] = None
            try:
                tcog = self.bot.get_cog("TicketCog")
                if tcog and getattr(tcog, 'db', None):
                    attachment_url = await tcog.db.get_attachment_url(msg.id)  # type: ignore
            except Exception:
                attachment_url = None
            if not attachment_url and msg.attachments:
                try:
                    attachment_url = msg.attachments[0].url
                except Exception:
                    attachment_url = None

            embeds = [e.to_dict() for e in msg.embeds] if msg.embeds else None
            member_obj: Optional[discord.Member] = None
            if guild:
                member_obj = guild.get_member(msg.author.id)
                if not member_obj:
                    try:
                        member_obj = await guild.fetch_member(msg.author.id)
                    except Exception:
                        member_obj = None
            badges = self._badge_labels(member_obj)
            username_color = None
            if self.cfg.colorize_usernames and member_obj and getattr(member_obj.top_role, 'color', None):
                try:
                    role_color = member_obj.top_role.color
                    if role_color and role_color.value != 0:
                        username_color = f"#{role_color.value:06x}"
                except Exception:
                    username_color = None
            html_content += self.renderer.format_message(dn, avatar_url, msg.content or "", msg.created_at, attachment_url, embeds, replied, badges=badges, username_color=username_color)

            cache[msg.id] = {
                "display_name": dn,
                "content": msg.content or "",
                "timestamp": msg.created_at,
                "attachment_url": attachment_url,
            }

            if i < 5:
                s = (msg.content or "").strip()
                if len(s) > 75:
                    s = s[:72] + "..."
                preview.append(f"**{dn}**: {s}")

        html_content += self.renderer.render_footer()
        url = await self._upload_to_github(f"transcript_{thread.id}.html", html_content)
        return url, "\n".join(preview)




    async def _upload_to_github(self, filename: str, content: str) -> Optional[str]:
        if not self.cfg.github_token or not Github:
            return None
        try:
            g = Github(self.cfg.github_token)
            repo = g.get_repo(self.cfg.github_repo)
            path = f"{self.cfg.transcript_folder}/{filename}"
            try:
                existing = repo.get_contents(path)
                repo.update_file(existing.path, f"Update {filename}", content, existing.sha)
            except GithubException as e:  # type: ignore
                if getattr(e, "status", None) == 404:
                    repo.create_file(path, f"Create {filename}", content)
                else:
                    raise
            return f"https://{repo.owner.login}.github.io/{repo.name}/{self.cfg.transcript_folder}/{filename}"  # type: ignore[attr-defined]
        except Exception as e:
            logger.error(f"GitHub upload error: {e}")
            return None

# (Legacy Views removed in V2 Upgrade)

# =====================
# The Cog
# =====================

class TicketCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg: TicketConfig | None = None
        self.db = TicketDB("data/tickets.db")
        self.transcripts: TranscriptService | None = None
        self.channel_cache: Dict[str, discord.abc.GuildChannel] = {}
        self.role_cache: Dict[str, discord.Role] = {}
        self._ready = False
        self._last_author_by_thread: Dict[int, int] = {}
        self._close_locks: Dict[int, asyncio.Lock] = {}


    def cog_unload(self) -> None:  # pragma: no cover
        pass

    async def cog_load(self):
        await self.db.connect()
        self.cfg = await TicketConfig.load()
        self.transcripts = TranscriptService(self.bot, self.cfg)
        self.bot.add_view(TicketPanelLayout(self))
        # Ensure cache warmup happens; though it needs bot cache causing potential race if bot not ready?
        # cog_load runs when cog is added. If bot is not ready, get_channel might return None.
        # But usually cog_load is fine. If not, we can keep a separate cache warmup task.
        # Let's simple call it.
        if self.bot.is_ready():
            await self._warm_caches()
        self._ready = True
        logger.info("TicketCog v2 core initialized.")

    @commands.Cog.listener()
    async def on_ready(self):
        if not self._ready:
            await self._warm_caches()


    async def _warm_caches(self):
        assert self.cfg
        channel_ids = {
            "ticket_logs": self.cfg.ticket_logs_channel_id,
            "admin_logs": self.cfg.admin_logs_channel_id,
            "attachment_storage": self.cfg.attachment_storage_channel_id,
            "mirrored_channel": self.cfg.admin_mirror_channel_id,
        }
        for name, cid in channel_ids.items():
            ch = self.bot.get_channel(cid)
            if ch:
                self.channel_cache[name] = ch
            else:
                logger.warning(f"Channel not found at startup: {name} ({cid})")
        guild = self.bot.get_guild(self.cfg.main_guild_id)
        if not guild:
            logger.warning("Main guild not found during cache warmup.")
            return
        role_ids = {
            "general_ticket": self.cfg.role_general_ticket,
            "art_team": self.cfg.role_art_team,
            "admin": self.cfg.role_admin,
            "senior_staff": self.cfg.role_senior_staff,
            "owner": self.cfg.role_owner,
            "architect": self.cfg.role_architect,
            "ticketmaster": self.cfg.role_ticketmaster,
            "mod_primary": self.cfg.role_mod_primary,
            "mod_secondary": self.cfg.role_mod_secondary,
            "mod_trial": self.cfg.role_mod_trial,
            "art_trial": self.cfg.role_art_trial,
            "ticket_trial": self.cfg.role_ticketmaster_trial,
        }
        for name, rid in role_ids.items():
            role = guild.get_role(rid)
            if role:
                self.role_cache[name] = role
            else:
                logger.warning(f"Role not found at startup: {name} ({rid})")

    def _ticket_color(self, ttype: TicketType) -> discord.Color:
        return {TicketType.ADMIN: discord.Color.red(), TicketType.ART: discord.Color.blurple()}.get(ttype, discord.Color.green())

    def _allowed_roles_for_type(self, ttype: TicketType) -> set[int]:
        """Returns a set of role IDs allowed to be in this ticket type."""
        assert self.cfg
        allowed = {self.cfg.role_owner} # Owner always allowed
        
        # Base Staff (always allowed in all tickets? Or just specific ones?)
        # Usually Mod/Senior/Admin/Architect/TicketMaster/Eman are "Staff"
        # But user wants to kick 'regular mod' from 'Appeal' (Admin) ticket.
        
        base_staff = {
            self.cfg.role_eman, self.cfg.role_ticketmaster, self.cfg.role_ticketmaster_trial,
            self.cfg.role_senior_staff, self.cfg.role_admin, self.cfg.role_architect,
            self.cfg.role_mod_primary, self.cfg.role_mod_secondary, self.cfg.role_mod_trial
        }

        if ttype == TicketType.GENERAL:
            allowed.update(base_staff)
            allowed.add(self.cfg.role_general_ticket)
        elif ttype == TicketType.ART:
             allowed.update(base_staff)
             allowed.add(self.cfg.role_art_team)
             allowed.add(self.cfg.role_art_trial)
             # allowed.add(self.cfg.role_fanart_mod) # Removed: mapped to art_team
        elif ttype == TicketType.ADMIN:
            # Admin tickets: Senior Staff, Admin, Architect, Owner only? 
            # Plus maybe Ticket Master if they handle appeals?
            # User said: "a regular mod shouldn't be in an Appeal ticket"
            allowed.add(self.cfg.role_senior_staff)
            allowed.add(self.cfg.role_admin)
            allowed.add(self.cfg.role_architect)
            # allowed.add(self.cfg.role_ticketmaster) # Policy decision? keeping strict for now based on "regular mod shouldn't be in Appeal"
        
        # Filter out None/0
        return {r for r in allowed if r}

    def _storage_channel(self) -> Optional[discord.abc.GuildChannel]:
        ch = self.channel_cache.get("attachment_storage")
        if not ch and self.cfg:
            ch = self.bot.get_channel(self.cfg.attachment_storage_channel_id)
            if ch:
                self.channel_cache["attachment_storage"] = ch
        return ch

    # ----- Slash Group -----
    # In discord.py, you define a Group instead of @slash_command for subcommands
    ticket_group = app_commands.Group(name="ticket", description="Support tickets management", guild_ids=[982182985862377522])

    @ticket_group.command(name="panel", description="Create a support ticket panel")
    @app_commands.check(is_staff)
    async def panel(self, interaction: Interaction):
        # Components V2: The LayoutView handles the UI text via TextDisplay
        await interaction.response.send_message(view=TicketPanelLayout(self))

    @ticket_group.command(name="pleasewait", description="Post the standard hold message for Appeal tickets")
    async def pleasewait(self, interaction: Interaction):
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("Use this in a server.", ephemeral=True)
            return
        assert self.cfg
        allowed = {self.cfg.role_senior_staff, self.cfg.role_admin, self.cfg.role_architect}
        if not any(r.id in allowed for r in interaction.user.roles):
            await interaction.response.send_message("You must be Senior Moderator or Admin to use this.", ephemeral=True)
            return
        if not isinstance(interaction.channel, discord.Thread):
            await interaction.response.send_message("Use this inside a ticket thread.", ephemeral=True)
            return
        row = await self.db.get_ticket_by_thread(interaction.channel.id)
        if not row:
            await interaction.response.send_message("This doesn’t appear to be a valid ticket thread.", ephemeral=True)
            return
        if row["status"] == "closed":
            await interaction.response.send_message("This ticket is already closed.", ephemeral=True)
            return
        if row["ticket_type"] != TicketType.ADMIN.value:
            await interaction.response.send_message("This command is only for Appeal/Admin tickets.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            orig_thread = await self.bot.fetch_channel(int(row["thread_id"]))
        except Exception:
            orig_thread = None
        if not orig_thread:
            await interaction.followup.send("Could not find the user-facing thread for this ticket.", ephemeral=True)
            return
        file_obj = None; file_err = None
        if self.cfg.please_wait_audio_path:
            try:
                file_obj = discord.File(self.cfg.please_wait_audio_path)
            except Exception as e:
                file_err = str(e)
        content = "[Please wait while we review your ticket]"
        try:
            if file_obj:
                await orig_thread.send(content=content, file=file_obj, allowed_mentions=discord.AllowedMentions.none())
            else:
                await orig_thread.send(content=content, allowed_mentions=discord.AllowedMentions.none())
        except Exception as e:
            await interaction.followup.send(f"Failed to post in the ticket thread: {e}", ephemeral=True)
            return
        if row["mirrored_thread_id"]:
            try:
                m = await self.bot.fetch_channel(int(row["mirrored_thread_id"]))
                if m:
                    await m.send(content=f"Hold message sent to user in Ticket #{row['ticket_number']}.", allowed_mentions=discord.AllowedMentions.none())
            except Exception:
                pass
        if file_err:
            await interaction.followup.send(f"Posted the message, but couldn’t attach audio (`{self.cfg.please_wait_audio_path}`): {file_err}", ephemeral=True)
        else:
            await interaction.followup.send("Posted the hold message (with audio if available).", ephemeral=True)

    @ticket_group.command(name="close", description="Manually close a ticket")
    @app_commands.check(is_staff)
    @app_commands.describe(thread="The ticket thread (optional, defaults to current channel)")
    async def close_cmd(self, interaction: Interaction, thread: Optional[discord.Thread] = None):
        target = thread or (interaction.channel if isinstance(interaction.channel, discord.Thread) else None)
        if not target:
            await interaction.response.send_message("Use this inside a ticket thread or specify a thread.", ephemeral=True)
            return
        row = await self.db.get_ticket_by_thread(target.id)
        if not row:
            await interaction.response.send_message("This doesn’t appear to be a valid ticket thread.", ephemeral=True)
            return
        if row["status"] == "closed":
            await interaction.response.send_message("This ticket is already closed.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        await self.close_ticket(target, interaction.user)
        try:
            await interaction.followup.send("The ticket has been closed.", ephemeral=True)
        except Exception:
            pass

    @ticket_group.command(name="redirect", description="Redirect a ticket to a different category")
    @app_commands.check(is_staff)
    @app_commands.describe(new_type="The new ticket type")
    async def redirect_cmd(self, interaction: Interaction, new_type: TicketType):
        target_thread = interaction.channel
        if not isinstance(target_thread, discord.Thread):
            await interaction.response.send_message("Use this inside a ticket thread.", ephemeral=True)
            return

        row = await self.db.get_ticket_by_thread(target_thread.id)
        if not row:
            await interaction.response.send_message("This doesn’t appear to be a valid ticket thread.", ephemeral=True)
            return
        
        current_type = TicketType(row["ticket_type"])
        if current_type == new_type:
            await interaction.response.send_message(f"This ticket is already {new_type.value}.", ephemeral=True)
            return

        await interaction.response.defer()
        
        # RECREATION LOGIC (Efficient Redirect)
        # 1. Create New Thread
        base_channel = target_thread.parent
        if not isinstance(base_channel, (discord.TextChannel, discord.ForumChannel)): # ForumChannel usually has threads too, but here likely TextChannel
             # fallback if somehow thread has no parent or weird state
             await interaction.followup.send("Could not find parent channel to create new thread.", ephemeral=True)
             return

        ticket_number = row["ticket_number"]
        ticket_owner_id = int(row["user_id"])
        
        # Pre-fetch messages for description & summary
        original_desc_text = "Redirected Ticket"
        msgs = []
        try:
             msgs = await self.db.get_messages_for_ticket(int(row["id"]))
             if msgs:
                 # Attempt to find the very first message which is typically the description
                 first_msg = msgs[0]
                 if first_msg["message"]:
                     original_desc_text = first_msg["message"]
        except Exception:
             pass
        
        try:
             # Basic name format
             user_obj = interaction.guild.get_member(ticket_owner_id)
             username = user_obj.name if user_obj else f"User"
             new_thread_name = f"{new_type.value} Ticket for {username}"
             
             new_thread = await base_channel.create_thread(
                 name=new_thread_name, 
                 type=discord.ChannelType.private_thread, 
                 auto_archive_duration=1440, 
                 invitable=False
             )
        except Exception as e:
             await interaction.followup.send(f"Failed to create new thread: {e}", ephemeral=True)
             return

        # 2. Add Owner
        if user_obj:
            try:
                await new_thread.add_user(user_obj)
            except Exception:
                pass # Maybe left server?

        # 3. Handle Mirroring (Admin Logic)
        new_mirror_id = None
        if new_type == TicketType.ADMIN:
             try:
                mirror_parent = self.bot.get_channel(self.cfg.admin_mirror_channel_id)
                old_mirror_id = row["mirrored_thread_id"]
                
                # If we already have a mirror, maybe we keep it? 
                # User said "delete the ticket and create a new one", implying full switch.
                # But preserving "Admin History" in the mirror is nice.
                # If we are ALREADY Admin, we wouldn't be redirecting to Admin (checked above).
                # So we are coming FROM General/Art -> TO Admin. 
                # So likely no mirror exists, or if it does (erroneously), we make a new one or link it.
                
                if isinstance(mirror_parent, discord.TextChannel):
                    mirror_thread_name = f"Admin - {new_thread_name}"
                    new_mirror_thread = await mirror_parent.create_thread(
                        name=mirror_thread_name,
                        type=discord.ChannelType.private_thread, 
                        auto_archive_duration=1440, 
                        invitable=False
                    )
                    new_mirror_id = new_mirror_thread.id

                    # Pings
                    pings: List[str] = []
                    staff_targets = [("senior_staff", "role_senior_staff"), ("owner", "role_owner"), ("admin", "role_admin")]
                    for key, cfg_attr in staff_targets:
                        role = self.role_cache.get(key)
                        if not role:
                             rid = getattr(self.cfg, cfg_attr, None)
                             if rid: role = interaction.guild.get_role(rid)
                        if role: pings.append(role.mention)
                    
                    ping_msg = f"{' '.join(pings)}\n" if pings else ""
                    await new_mirror_thread.send(content=f"{ping_msg}**REDIRECT ALERT**\nTicket #{ticket_number} redirected to ADMIN.\n**New Thread:** {new_thread.mention}", allowed_mentions=discord.AllowedMentions(roles=True, users=True))
                    
                    ping_msg = f"{' '.join(pings)}\n" if pings else ""
                    await new_mirror_thread.send(content=f"{ping_msg}**REDIRECT ALERT**\nTicket #{ticket_number} redirected to ADMIN.\n**New Thread:** {new_thread.mention}", allowed_mentions=discord.AllowedMentions(roles=True, users=True))
                    
                    # Mirror the Full Dashboard (Buttons + History)
                    # Use mirrored_thread.id so the close button works
                    prev_mirror = await self.db.get_previous_tickets(ticket_owner_id)
                    view_mirror = TicketDashboardLayout(self, prev_mirror, f"Redirected from previous thread.\n**Original Issue:** {original_desc_text}", new_mirror_id, ticket_number, (user_obj or interaction.user), new_type)
                    await new_mirror_thread.send(view=view_mirror)
                    
                    await new_thread.send(content=("**Note:** This Ticket has been upgraded to an Admin Ticket. Messages are now mirrored to Senior Staff."), allowed_mentions=discord.AllowedMentions.none())

             except Exception as e:
                 logger.error(f"Failed to create mirror: {e}")

        elif current_type == TicketType.ADMIN and new_type != TicketType.ADMIN:
             # Downgrading from Admin -> General/Art
             # Should we delete the OLD mirror?
             # Yes, cleanup.
             old_mirror_id = row["mirrored_thread_id"]
             if old_mirror_id:
                 try:
                     om = await self.bot.fetch_channel(int(old_mirror_id))
                     if om: await om.delete()
                 except: pass
        
        # 4. Update Database (Atomic Switch)
        # We preserve the ticket_id and history, just swapping the container.
        try:
             await self.db.db.execute(
                 "UPDATE ticket SET ticket_type=?, thread_id=?, mirrored_thread_id=? WHERE id=?", 
                 (new_type.value, new_thread.id, new_mirror_id, row["id"])
             )
        except Exception as e:
             await interaction.followup.send(f"DB Update failed inv: {e}", ephemeral=True)
             return

        # 5. Dashboard / Pings in New Thread
        mention_txt = ""
        if new_type == TicketType.ART:
             r = self.role_cache.get("art_team") or interaction.guild.get_role(self.cfg.role_art_team)
             if r: mention_txt = r.mention
        elif new_type == TicketType.GENERAL:
             r = self.role_cache.get("general_ticket") or interaction.guild.get_role(self.cfg.role_general_ticket)
             if r: mention_txt = r.mention
        
        # We can repost the Dashboard View so they have controls in the new thread
        prev = await self.db.get_previous_tickets(ticket_owner_id)
        
        view = TicketDashboardLayout(self, prev, "Ticket Redirected from previous thread.", new_thread.id, ticket_number, (user_obj or interaction.user), new_type)
        content = f"🔄 **Ticket Redirected** to `{new_type.value}`."
        if mention_txt: content = f"{mention_txt} {content}"
        
        # Split message to avoid IS_COMPONENTS_V2 content restriction
        await new_thread.send(content=content, allowed_mentions=discord.AllowedMentions(roles=True, users=True))
        await new_thread.send(view=view)

        # 5.5 Forward Summary (Recent History)
        try:
             if msgs:
                 # Last 10 messages?
                 recent = msgs[-10:]
                 summary_lines = []
                 for m_row in recent:
                     # m_row: id, user_id, message, timestamp, ...
                     muid = m_row["user_id"]
                     if not muid: continue
                     
                     # Resolving name might be slow if not cached, but we can try basic cache or "User"
                     muser = interaction.guild.get_member(muid) or self.bot.get_user(muid)
                     name = muser.display_name if muser else f"User {muid}"
                     
                     txt = m_row["message"] or "[Attachment/Embed]"
                     # Truncate
                     if len(txt) > 100: txt = txt[:97] + "..."
                     summary_lines.append(f"**{name}**: {txt}")
                 
                 if summary_lines:
                     embed_summary = discord.Embed(
                         title="📄 Recent Ticket History",
                         description="\n".join(summary_lines),
                         color=discord.Color.light_grey()
                     )
                     embed_summary.set_footer(text="Full history preserved in transcript.")
                     await new_thread.send(embed=embed_summary)
        except Exception as e:
             logger.warning(f"Failed to post summary: {e}")
        
        # Log
        await self.db.log_message(int(row["id"]), interaction.user.id, f"Ticket redirected to {new_type.value} (Thread Recreated)")

        # 6. Delete Old Thread
        try:
            await interaction.followup.send(f"Redirecting to {new_thread.mention}... this thread will self-destruct.", ephemeral=True)
            await asyncio.sleep(2) # Give them a chance to see the message / click link? 
            # Actually, if we delete, they lose the link. 
            # But the new thread should appear in their sidebar if they are added.
            if target_thread:
                await target_thread.delete()
        except Exception:
            pass

    # ----- Core actions -----
    async def create_ticket(self, interaction: Interaction, user: discord.User, description: str, ttype: TicketType):
        await interaction.response.defer(ephemeral=True)
        assert self.cfg
        try:
            base_channel = interaction.channel
            if not isinstance(base_channel, (discord.TextChannel, discord.Thread)):
                await interaction.followup.send("Run this in a text channel where threads are allowed.", ephemeral=True)
                return
            thread_name = f"{ttype.value} Ticket for {user.name}"
            # note: discord.py create_thread arguments
            thread = await base_channel.create_thread(name=thread_name, type=discord.ChannelType.private_thread, auto_archive_duration=1440, invitable=False)
            await thread.add_user(user)

            # Generate number earlier for mirror usage
            ticket_number = await self.db.get_next_ticket_number()
            
            # Fetch previous tickets for dashboard
            prev = await self.db.get_previous_tickets(user.id)

            mirrored_thread = None
            if ttype == TicketType.ADMIN:
                mirror_parent = self.bot.get_channel(self.cfg.admin_mirror_channel_id)
                if isinstance(mirror_parent, discord.TextChannel):
                    mirrored_thread = await mirror_parent.create_thread(name=f"Admin - {thread_name}", type=discord.ChannelType.private_thread, auto_archive_duration=1440, invitable=False)
                    pings: List[str] = []
                    # Map cache keys to their config attribute names for fallback lookup
                    staff_targets = [
                        ("senior_staff", "role_senior_staff"), 
                        ("owner", "role_owner"), 
                        ("admin", "role_admin")
                    ]
                    
                    for key, cfg_attr in staff_targets:
                        role = self.role_cache.get(key)
                        if not role:
                            rid = getattr(self.cfg, cfg_attr, None)
                            if rid:
                                role = interaction.guild.get_role(rid)
                        if role:
                            pings.append(role.mention)
                    if pings:
                         await async_retry(mirrored_thread.send, content=f"{' '.join(pings)}\n**ADMIN TICKET ALERT**\n{user.mention} opened an admin ticket.\n**Original:** {thread.mention}", allowed_mentions=discord.AllowedMentions(roles=True, users=True))
                    
                    # Mirror the Full Dashboard (Buttons + History)
                    # Use mirrored_thread.id so the close button works for this thread context
                    view_mirror = TicketDashboardLayout(self, prev, description, mirrored_thread.id, ticket_number, user, ttype)
                    await async_retry(mirrored_thread.send, view=view_mirror)
                    
                    await async_retry(thread.send, content=("**Note:** This is an Admin Ticket. Your messages will be mirrored to a secure channel accessible only to senior staff."), allowed_mentions=discord.AllowedMentions.none())

            ticket_id = await self.db.create_ticket(ticket_number, user.id, thread.id, ttype, mirrored_thread.id if mirrored_thread else None)
            await self.db.log_message(ticket_id, user.id, description)

            # Components V2: Dashboard Logic (Embed data now native in view)
            view = TicketDashboardLayout(self, prev, description, thread.id, ticket_number, user, ttype)

            await async_retry(thread.send, view=view, allowed_mentions=discord.AllowedMentions.none())
            if ttype == TicketType.ART:
                role = self.role_cache.get("art_team")
                if not role:
                     role = interaction.guild.get_role(self.cfg.role_art_team)
                if role:
                    await async_retry(thread.send, content=f"{role.mention} — new art ticket from {user.mention}", allowed_mentions=discord.AllowedMentions(roles=True, users=True))
            elif ttype == TicketType.GENERAL:
                role = self.role_cache.get("general_ticket")
                if not role:
                     role = interaction.guild.get_role(self.cfg.role_general_ticket)
                if role:
                    await async_retry(thread.send, content=f"{role.mention} — new general ticket from {user.mention}", allowed_mentions=discord.AllowedMentions(roles=True, users=True))
                else:
                    # Fallback if role completely missing?
                    # The user said "You are not pinging", so likely it was missing.
                    logger.warning(f"Could not find On Duty role {self.cfg.role_general_ticket}")

            await interaction.followup.send(f"{ttype.value} Ticket #{ticket_number} created successfully.", ephemeral=True)
        except Exception as e:
            logger.exception("Ticket creation error")
            await interaction.followup.send(f"Error creating ticket: {e}", ephemeral=True)

    async def close_ticket(self, thread: discord.Thread, closed_by: discord.Member) -> None:
        row = await self.db.get_ticket_by_thread(thread.id)
        if not row:
            raise ValueError("Ticket not found for this thread.")

        # Per-ticket lock prevents races when two people try to close at once
        tid = int(row["id"])
        if not hasattr(self, "_close_locks"):
            self._close_locks = {}
        lock = self._close_locks.setdefault(tid, asyncio.Lock())

        async with lock:
            if row["status"] == "closed":
                return

            # Mark closed immediately (fast path)
            await self.db.update_ticket_status(tid, "closed")
            assert self.cfg
            ttype = TicketType(row["ticket_type"])
            color = self._ticket_color(ttype)

            # Prepare initial log embed (no transcript yet)
            try:
                creator = await self.bot.fetch_user(int(row["user_id"]))
            except Exception:
                creator = None
            creator_info = f"{creator.mention} ({creator.name})" if creator else f"Unknown User (ID: {row['user_id']})"

            embed = discord.Embed(
                title=f"{row['ticket_type']} Ticket #{row['ticket_number']} Closed",
                description=f"Ticket closed by {closed_by.mention}.",
                color=color,
                timestamp=dt.datetime.now(),
            )
            embed.add_field(name="User", value=creator_info, inline=True)
            embed.add_field(name="Closed By", value=f"{closed_by.mention} ({closed_by.name})", inline=True)
            try:
                embed.set_footer(text=f"Ticket #{row['ticket_number']}", icon_url=closed_by.display_avatar.url)
            except Exception:
                pass

            log_channel_id = self.cfg.admin_logs_channel_id if ttype == TicketType.ADMIN else self.cfg.ticket_logs_channel_id
            log_ch = self.bot.get_channel(log_channel_id)
            log_msg = None
            if isinstance(log_ch, (discord.TextChannel, discord.Thread)):
                try:
                    log_msg = await log_ch.send(embed=embed)
                    await self.db.update_log_message_id(tid, log_msg.id)
                except Exception as e:
                    logger.error(f"Failed to log ticket closure: {e}")
            else:
                logger.error("Log channel not found.")

            # Finish heavy work in the background: transcript + log edit + delete threads
            async def finalize():
                try:
                    url, preview = (None, "")
                    if self.transcripts:
                        try:
                            url, preview = await asyncio.wait_for(
                                self.transcripts.generate(thread, row["ticket_number"], ttype),
                                timeout=20.0,
                            )
                        except asyncio.TimeoutError:
                            logger.warning(f"Transcript generation timed out for ticket #{row['ticket_number']}")
                            url, preview = (None, "")
                        except Exception as e:
                            logger.exception(f"Transcript generation failed for ticket #{row['ticket_number']}: {e}")
                            url, preview = (None, "")


                    if log_msg:
                        new = discord.Embed(
                            title=f"{row['ticket_type']} Ticket #{row['ticket_number']} Closed",
                            description=f"Ticket closed by {closed_by.mention}.",
                            color=color,
                            timestamp=dt.datetime.now(),
                        )
                        new.add_field(name="User", value=creator_info, inline=True)
                        new.add_field(name="Closed By", value=f"{closed_by.mention} ({closed_by.name})", inline=True)
                        if preview:
                            new.add_field(name="Preview of Transcript", value=preview[:1000], inline=False)
                        
                        view = View()
                        if url:
                            view.add_item(Button(label="View Transcript", style=ButtonStyle.link, url=url))
                        
                        try:
                            await log_msg.edit(embed=new, view=view)
                        except Exception:
                            pass
                finally:
                    for tid2 in [row["thread_id"], row["mirrored_thread_id"]]:
                        if not tid2:
                            continue
                        try:
                            t = await self.bot.fetch_channel(int(tid2))
                            if t:
                                await t.delete()
                        except discord.NotFound:
                            pass
                        except Exception as e:
                            logger.warning(f"Could not delete thread {tid2}: {e}")
                    self._close_locks.pop(tid, None)

            # Fire and forget the background finalization
            asyncio.create_task(finalize())

    @commands.Cog.listener()
    async def on_interaction(self, interaction: Interaction):
        """Global listener for persistent ticket close buttons."""
        if not interaction.type == discord.InteractionType.component:
            return
        cid = interaction.data.get("custom_id", "")
        if not cid.startswith("ticket_close:"):
            return

        # It's a close button. Parse the thread ID from the custom ID.
        try:
            _, thread_id_str = cid.split(":", 1)
            target_thread_id = int(thread_id_str)
        except ValueError:
            return

        # Basic permission / validity checks
        # 1. Is the interaction channel the thread?
        channel = interaction.channel
        if not channel or channel.id != target_thread_id:
             # Fallback: maybe the button was clicked in the thread but channel obj is partial?
             if interaction.message and interaction.message.channel.id == target_thread_id:
                 channel = interaction.message.channel
             else:
                 await interaction.response.send_message("Please use the button inside the ticket thread.", ephemeral=True)
                 return
        
        if not isinstance(channel, discord.Thread):
             # Could be deleted thread?
             await interaction.response.send_message("Thread not found.", ephemeral=True)
             return

        # 2. Check DB
        row = await self.db.get_ticket_by_thread(target_thread_id)
        if not row:
             await interaction.response.send_message("Ticket not found in database.", ephemeral=True)
             return
        
        # 3. Permissions
        is_owner = interaction.user.id == int(row["user_id"])
        is_staff_member = await is_staff(interaction, quiet=True)
        if not (is_owner or is_staff_member):
             await interaction.response.send_message("Only the ticket opener or staff can close this ticket.", ephemeral=True)
             return

        # 4. Close
        try:
             await interaction.response.defer(ephemeral=True)
        except Exception:
             pass 
        
        try:
            await self.close_ticket(channel, interaction.user)
            try:
                 await interaction.followup.send("Closing ticket...", ephemeral=True)
            except Exception:
                 pass
        except Exception as e:
             logger.exception("Global close listener error")
             try:
                 await interaction.followup.send(f"Error closing ticket: {e}", ephemeral=True)
             except Exception:
                 pass


    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        if not isinstance(message.channel, discord.Thread):
            return
        row = await self.db.get_ticket_by_thread(message.channel.id)
        if not row or row["status"] == "closed":
            return
        try:
            await self.db.log_message(ticket_id=int(row["id"]), user_id=message.author.id, content=message.content or "", attachment_url=(message.attachments[0].url if message.attachments else None), embed_data=[e.to_dict() for e in message.embeds] if message.embeds else None, replied_message_id=(message.reference.message_id if message.reference else None), message_id=message.id, content_type=("image" if message.attachments else "text"))
        except Exception as e:
            logger.debug(f"Message log insert failed: {e}")
        if message.attachments:
            storage = self._storage_channel()
            if isinstance(storage, (discord.TextChannel, discord.Thread)):
                for att in message.attachments:
                    try:
                        if att.size > 25 * 1024 * 1024:
                            # Too large to re-upload, just save the URL
                            await self.db.update_attachment_url(message.id, att.url)
                            continue
                        
                        file = await att.to_file()
                        sent = await storage.send(file=file)
                        if sent.attachments:
                            await self.db.update_attachment_url(message.id, sent.attachments[0].url)
                    except Exception as e:
                        logger.error(f"Attachment forwarding error: {e}")
        if row["ticket_type"] == TicketType.ADMIN.value and row["mirrored_thread_id"]:
            try:
                await self._mirror_message(message, row)
            except Exception as e:
                logger.debug(f"Mirror error: {e}")

    async def _get_webhook(self, channel: discord.TextChannel) -> discord.Webhook:
        webhooks = await channel.webhooks()
        for w in webhooks:
            if w.user == self.bot.user:
                return w
        return await channel.create_webhook(name="Ticket Mirror")

    async def _mirror_message(self, message: discord.Message, row: aiosqlite.Row) -> None:
        orig_id = int(row["thread_id"]) if row["thread_id"] else None
        mirror_id = int(row["mirrored_thread_id"]) if row["mirrored_thread_id"] else None
        if not orig_id or not mirror_id:
            return

        is_from_original = False
        if message.channel.id == orig_id:
            dest_id = mirror_id; is_from_original = True
        elif message.channel.id == mirror_id:
            dest_id = orig_id; is_from_original = False
        else:
            return

        try:
            dest = await self.bot.fetch_channel(dest_id)
        except Exception:
            dest = None
        if not dest:
            return

        content = (message.content or "")
        if FORWARDED_MARKER in content:
            return

        files = []
        for a in message.attachments:
            try:
                if a.size > 25 * 1024 * 1024:
                     content += f"\n[Reference: Large Attachment - {a.filename}]({a.url})"
                     continue
                files.append(await a.to_file())
            except Exception:
                content += f"\n[Attachment {a.filename} not copied]"

        embeds = []
        for e in message.embeds:
             # Mirror more types (rich, image, link, video)
             # Note: 'link' and 'video' are often auto-generated from URL in content.
             # If content is present, Discord might duplicate them if we send them explicitly.
             # But 'rich' and 'image' (if not from URL) are safe.
             # Let's try to be permissive as user requested "MIRROR EMBEDS!"
             if e.type in ('rich', 'image', 'article', 'link', 'video'):
                 embeds.append(e)

        # User -> Admin: Use Webhook for impersonation
        if is_from_original and isinstance(dest, discord.Thread):
            try:
                parent = dest.parent
                if isinstance(parent, discord.TextChannel):
                    webhook = await self._get_webhook(parent)
                    
                    # Prepare username/avatar
                    username = message.author.display_name
                    avatar_url = message.author.display_avatar.url
                    
                    # Handle replies slightly differently for webhook (can't reply to ID easily across threads without reference? generic reply text)
                    if message.reference:
                        # minimal visual indication
                        pass 

                    await webhook.send(
                        content=content + FORWARDED_MARKER,
                        username=username,
                        avatar_url=avatar_url,
                        thread=dest,
                        files=files,
                        embeds=embeds,
                        allowed_mentions=discord.AllowedMentions(roles=False, users=False)
                    )
                    return
            except Exception as e:
                logger.error(f"Webhook mirror failed: {e}")
                # Fallback to normal send
        
        # Admin -> User OR Fallback
        prefix = ""
        same_author = self._last_author_by_thread.get(message.channel.id) == message.author.id
        if not same_author and not is_from_original: # Admin replying to user
             prefix = ""

        try:
            await dest.send(content=(prefix + content + FORWARDED_MARKER), files=files, embeds=embeds, allowed_mentions=discord.AllowedMentions(roles=False, users=False))
            self._last_author_by_thread[message.channel.id] = message.author.id
        except Exception:
             pass

# =====================
# Cog setup
# =====================

async def setup(bot: commands.Bot):
    await bot.add_cog(TicketCog(bot))
    logger.info("ticket_cog_v2_core loaded.")