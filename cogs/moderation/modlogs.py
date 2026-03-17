import re
import discord
from discord import app_commands, Interaction, ButtonStyle, SelectOption, Embed, Color, TextStyle
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput, LayoutView, Container, Section, TextDisplay, ActionRow, Separator
from core.database import DatabaseManager
from datetime import datetime, timedelta, timezone
from helpers import is_staff, is_hstaff, get_role_id


def parse_duration(s: str) -> datetime | None:
    """Parse a duration string like '1d', '2h30m', '10m' into a UTC datetime offset from now."""
    pattern = re.fullmatch(
        r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?",
        s.strip().lower()
    )
    if not pattern or not any(pattern.groups()):
        return None
    days    = int(pattern.group(1) or 0)
    hours   = int(pattern.group(2) or 0)
    minutes = int(pattern.group(3) or 0)
    seconds = int(pattern.group(4) or 0)
    delta = timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
    if delta.total_seconds() <= 0:
        return None
    return datetime.now(timezone.utc) + delta

# ────────────────────────────────────────────────────────────────────────────────
# Modals
# ────────────────────────────────────────────────────────────────────────────────

class NoteModal(Modal):
    def __init__(self, bot, cog, user, default_text=""):
        super().__init__(title=f"Add Note for {user.display_name}", timeout=None)
        self.bot = bot
        self.cog = cog
        self.user = user

        self.note_content = TextInput(
            label="Note Content",
            placeholder="Enter the note details here...",
            style=TextStyle.paragraph,
            min_length=3,
            max_length=1900,
            required=True,
            default=default_text
        )
        self.add_item(self.note_content)

    async def on_submit(self, interaction: Interaction):
        if not await is_staff(interaction):
             await interaction.response.send_message("You do not have permission to add notes.", ephemeral=True)
             return

        note_text = self.note_content.value
        timestamp = int(datetime.utcnow().timestamp())
        
        try:
            await self.cog.save_note_async(
                case_type="Note",
                user_id=str(self.user.id),
                user_name=str(self.user),
                moderator_id=str(interaction.user.id),
                moderator_name=str(interaction.user),
                text=note_text,
                timestamp=timestamp
            )
            
            embed = Embed(
                title="Note Added",
                description=f"**User:** {self.user.mention}\n**Moderator:** {interaction.user.mention}\n**Note:** {note_text}",
                color=Color.green(),
                timestamp=datetime.utcnow()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)

        except Exception as e:
             await interaction.response.send_message(f"Failed to add note: {e}", ephemeral=True)

class EditReasonModal(Modal):
    def __init__(self, cog, log_id: int, current_reason: str, parent_view):
        super().__init__(title=f"Edit Reason: Log #{log_id}", timeout=None)
        self.cog = cog
        self.log_id = log_id
        self.parent_view_to_update = parent_view # This is the List View

        self.reason_input = TextInput(
            label="New Reason",
            style=TextStyle.paragraph,
            max_length=1000,
            required=True,
            default=current_reason
        )
        self.add_item(self.reason_input)

    async def on_submit(self, interaction: Interaction):
        new_reason = self.reason_input.value
        await self.cog.update_log_reason(self.log_id, new_reason)
        
        await interaction.response.send_message("<:success:1364819193203261450> Reason updated for Log #{self.log_id}.", ephemeral=True)
        
        # Trigger explicit rebuild of the parent list view
        await self.parent_view_to_update.update_view(interaction, new_interaction=False)


# ────────────────────────────────────────────────────────────────────────────────
# Views (Components V2)
# ────────────────────────────────────────────────────────────────────────────────

class LogManagementView(View):
    def __init__(self, cog, log_data, parent_view):
        super().__init__(timeout=180)
        self.cog = cog
        self.log_data = log_data
        self.log_id = log_data["id"]
        self.parent_view = parent_view

        edit_btn = Button(label="Edit Reason", style=ButtonStyle.primary, emoji="✏️")
        edit_btn.callback = self.edit_cb
        self.add_item(edit_btn)

        del_btn = Button(label="Delete Log", style=ButtonStyle.danger, emoji="🗑️")
        del_btn.callback = self.delete_cb
        self.add_item(del_btn)
        
        close_btn = Button(label="Close", style=ButtonStyle.secondary)
        close_btn.callback = self.close_cb
        self.add_item(close_btn)

    async def edit_cb(self, interaction: Interaction):
        await interaction.response.send_modal(EditReasonModal(self.cog, self.log_id, self.log_data["reason"], self.parent_view))

    async def delete_cb(self, interaction: Interaction):
        # Permission Check
        ticket_master_role = interaction.guild.get_role(get_role_id("ticket_master"))
        ticket_master_trial_role = interaction.guild.get_role(get_role_id("ticketmaster_trial"))
        highest_role = interaction.user.top_role
        
        if (highest_role == ticket_master_role or highest_role == ticket_master_trial_role) and str(self.log_data.get("moderator_id")) != str(interaction.user.id):
             return await interaction.response.send_message("You cannot delete logs not created by you.", ephemeral=True)

        await self.cog.delete_log(self.log_id)
        
        # Post Log deletion log
        await self.cog.post_log(
            interaction=interaction,
            log_type=self.log_data['case_type'],
            user=interaction.user,
            victim=discord.Object(id=self.log_data['user_id']),
            reason=f"Log #{self.log_id} deleted.",
            action="delete"
        )
        
        await interaction.response.send_message(f"🗑️ Log #{self.log_id} deleted.", ephemeral=True)
        await self.parent_view.update_view(interaction, new_interaction=False)

    async def close_cb(self, interaction: Interaction):
        await interaction.response.edit_message(content="Action cancelled.", view=None)

class ModlogsLayout(LayoutView):
    def __init__(self, cog, logs_data, user: discord.User, restricted: bool = False):
        super().__init__(timeout=180)
        self.cog = cog
        self.full_logs = logs_data
        self.user = user
        self.restricted = restricted # If True, force Note view only
        self.current_logs = logs_data 
        
        # Pagination
        self.page = 1
        self.per_page = 5 
        self.max_page = 1
        
        # Filter State
        self.filter_type = "Note" if restricted else "All"
        
        self.apply_filter() # Initial calculation
        self.update_content()

    def _calculate_pages(self):
        self.max_page = max(1, (len(self.current_logs) + self.per_page - 1) // self.per_page)
        if self.page > self.max_page: self.page = self.max_page

    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)
    
    async def update_view(self, interaction: Interaction, new_interaction=True):
        # Re-fetch based on restriction
        limit = 50 if self.restricted else 200
        case_type = "Note" if self.restricted else None
        
        new_logs = await self.cog.fetch_user_logs(self.user.id, limit=limit, case_type=case_type)
        self.full_logs = new_logs
        self.apply_filter() 
        
        self.update_content()
        if self.message:
            try:
                await self.message.edit(view=self)
            except: pass

    def apply_filter(self):
        if self.restricted:
            self.current_logs = [l for l in self.full_logs if l['case_type'] == "Note"]
        elif self.filter_type == "All":
            self.current_logs = self.full_logs
        else:
            self.current_logs = [l for l in self.full_logs if l['case_type'] == self.filter_type]
        
        self.page = 1
        self._calculate_pages()

    def build_container(self) -> Container:
        container = Container(accent_color=Color(0xF1C40F)) 
        
        # Header
        title_suffix = "(Notes Only)" if self.restricted else ""
        filter_status = f"Filter: {self.filter_type}"
        stats = f"Total Logs: {len(self.current_logs)}"
        container.add_item(TextDisplay(f"# 📜 Modlogs: {self.user.name} {title_suffix}\n{filter_status} | {stats}"))
        
        # Filter Dropdown Row (Only if NOT restricted)
        if not self.restricted:
            categories = sorted(list(set(l['case_type'] for l in self.full_logs)))
            if "All" not in categories: categories.insert(0, "All")
            
            filter_row = ActionRow()
            sel = Select(placeholder="Filter by Type...", options=[
                SelectOption(label=c, value=c, default=(c==self.filter_type)) for c in categories
            ], custom_id="filter_select")
            sel.callback = self.filter_callback
            filter_row.add_item(sel)
            container.add_item(filter_row)
        
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Log Sections
        start = (self.page - 1) * self.per_page
        end = start + self.per_page
        visible_logs = self.current_logs[start:end]

        if not visible_logs:
            container.add_item(TextDisplay("*No logs found.*"))
        
        for log in visible_logs:
            ts_display = f"<t:{log['timestamp']}:D>"
            header_txt = f"**Case #{log['id']}** | {str(log['case_type']).upper()} | {ts_display}"
            
            reason_txt = log['reason']
            if len(reason_txt) > 200: reason_txt = reason_txt[:200] + "..."
            
            body = f"**Mod:** {log['moderator']}\n*Reason:* {reason_txt}"
            
            btn = Button(style=ButtonStyle.secondary, emoji="⚙️", custom_id=f"manage_{log['id']}")
            btn.callback = self.make_manage_callback(log)
            
            container.add_item(Section(f"{header_txt}\n{body}", accessory=btn))

        # Pagination
        nav_row = ActionRow()
        prev_btn = Button(label="◀️", disabled=(self.page <= 1))
        prev_btn.callback = self.prev_cb
        nav_row.add_item(prev_btn)
        
        count_btn = Button(label=f"Page {self.page}/{self.max_page}", disabled=True, style=ButtonStyle.secondary)
        nav_row.add_item(count_btn)
        
        next_btn = Button(label="▶️", disabled=(self.page >= self.max_page))
        next_btn.callback = self.next_cb
        nav_row.add_item(next_btn)
        
        container.add_item(nav_row)

        return container

    def make_manage_callback(self, log):
        async def cb(interaction: Interaction):
            menu = LogManagementView(self.cog, log, self)
            await interaction.response.send_message(f"**Manage Log #{log['id']}**", view=menu, ephemeral=True)
        return cb

    async def filter_callback(self, interaction: Interaction):
        val = interaction.data['values'][0]
        self.filter_type = val
        self.apply_filter()
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def prev_cb(self, interaction: Interaction):
        self.page -= 1
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def next_cb(self, interaction: Interaction):
        self.page += 1
        self.update_content()
        await interaction.response.edit_message(view=self)


# ────────────────────────────────────────────────────────────────────────────────
# Appeal System
# ────────────────────────────────────────────────────────────────────────────────

class BanAppealView(View):
    def __init__(self, bot, user_id):
        super().__init__(timeout=None)
        self.bot = bot
        self.user_id = user_id
        # We use a custom_id that includes the user_id to identify, but for DMs persistence
        # generic "appeal_btn" is enough if we check interaction.user.id
        # However, to be "PERMANENT" and stateless, we rely on the bot listening to "appeal_btn"
        # Since the button is in DM, anyone clicking it is the user.
        
        btn = Button(label="Appeal Ban", style=ButtonStyle.primary, custom_id="ban_appeal_btn", emoji="📜")
        btn.callback = self.appeal_cb
        self.add_item(btn)

    async def appeal_cb(self, interaction: Interaction):
        # Check if already appealed
        cog = self.bot.get_cog("ModerationLogsCog")
        if not cog: return await interaction.response.send_message("System not ready.", ephemeral=True)
        
        # Check DB
        status = await cog.get_appeal_status(interaction.user.id)
        if status in ["PENDING", "APPROVED", "DENIED", "BLACKLISTED"]:
            if status == "PENDING": msg = "You already have a pending appeal."
            elif status == "APPROVED": msg = "Your appeal was approved."
            elif status == "DENIED": msg = "Your appeal was denied. You may not appeal again."
            elif status == "BLACKLISTED": msg = "You have been blacklisted from appealing."
            return await interaction.response.send_message(embed=Embed(description=f"<:cancel:1364819269040345180> {msg}", color=Color.red()), ephemeral=True)

        # Pass Interaction Message context
        mid = interaction.message.id if interaction.message else None
        cid = interaction.channel_id
        await interaction.response.send_modal(AppealModal(cog, mid, cid))

class AppealModal(Modal):
    def __init__(self, cog, origin_mid, origin_cid):
        super().__init__(title="Ban Appeal", timeout=None)
        self.cog = cog
        self.origin_mid = origin_mid
        self.origin_cid = origin_cid
        
        self.reason = TextInput(
            label="Why should you be unbanned?",
            placeholder="Explain your situation here...",
            style=TextStyle.paragraph,
            min_length=50,
            max_length=2000,
            required=True
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            # Create Appeal with DM Context
            await self.cog.create_appeal(interaction.user, self.reason.value, self.origin_mid, self.origin_cid)
            await interaction.followup.send(embed=Embed(description="<:success:1364819193203261450> Your appeal has been submitted for review.", color=Color.green()), ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error submitting appeal: {e}", ephemeral=True)

class AppealDecisionModal(Modal):
    def __init__(self, cog, user_id, appeal_id, action, original_view):
        super().__init__(title=f"{action.capitalize()} Appeal", timeout=None)
        self.cog = cog
        self.user_id = user_id
        self.appeal_id = appeal_id
        self.action = action
        self.original_view = original_view
        
        self.reason = TextInput(
            label="Reason / Note",
            placeholder=f"Reason for {action.lower()}ing...",
            style=TextStyle.paragraph,
            required=True
        )
        self.add_item(self.reason)

    async def fallback_dm_edit(self, interaction, text, color):
        try:
            # Fetch stored DM info
            row = await self.cog.db.fetchrow("SELECT dm_message_id, dm_channel_id FROM appeals WHERE id = ?", (self.appeal_id,))
            if row and row[0] and row[1]:
                mid, cid = row[0], row[1]
                # We need to fetch the channel using the bot
                # Since we likely don't share a guild, we might need to use fetch_user -> create_dm logic or direct fetch_channel if cached
                # Or just use the user object we already fetched
                user = interaction.guild.get_member(self.user_id) or await self.cog.bot.fetch_user(self.user_id)
                if user:
                    # Try to fetch message from user DM channel
                    # If we don't have the DM channel object ready:
                    if not user.dm_channel: await user.create_dm()
                    
                    try:
                         # Attempt edit
                         msg = await user.dm_channel.fetch_message(mid)
                         
                         # Construct Update
                         embed = msg.embeds[0]
                         embed.color = color
                         embed.add_field(name=f"UPDATE: {self.action}", value=text, inline=False)
                         embed.set_footer(text="Decision Finalized")
                         
                         # Remove Button
                         await msg.edit(embed=embed, view=None)
                    except:
                         pass
        except: 
            pass

    async def on_submit(self, interaction: Interaction):
        await interaction.response.defer()
        reason_text = self.reason.value
        user = interaction.guild.get_member(self.user_id) or await self.cog.bot.fetch_user(self.user_id)
        
        mod_name = interaction.user.name
        
        try:
            if self.action == "APPROVE":
                await interaction.guild.unban(user, reason=f"Appeal Approved by {mod_name}: {reason_text}")
                await self.cog.update_appeal_status(self.appeal_id, "APPROVED", interaction.user)
                await DisableAppealButtons(self.original_view, f"Approved by {mod_name}\nNote: {reason_text}", Color.green(), interaction)
                
                success = False
                try: 
                    await user.send(embed=Embed(title="Appeal Approved", description=f"You have been unbanned from **{interaction.guild.name}**.\n\n**Note:** {reason_text}", color=Color.green()))
                    success = True
                except: pass
                
                if not success: await self.fallback_dm_edit(interaction, f"Appeal APPROVED by {mod_name}: {reason_text}", Color.green())
            
            elif self.action == "DENY":
                await self.cog.update_appeal_status(self.appeal_id, "DENIED", interaction.user)
                await DisableAppealButtons(self.original_view, f"Denied by {mod_name}\nNote: {reason_text}", Color.red(), interaction)
                
                success = False
                try: 
                    await user.send(embed=Embed(title="Appeal Denied", description=f"Your appeal for **{interaction.guild.name}** has been denied.\n\n**Reason:** {reason_text}", color=Color.red()))
                    success = True
                except: pass
                
                if not success: await self.fallback_dm_edit(interaction, f"Appeal DENIED by {mod_name}: {reason_text}", Color.red())

            elif self.action == "BLOCK":
                await self.cog.update_appeal_status(self.appeal_id, "BLACKLISTED", interaction.user)
                await DisableAppealButtons(self.original_view, f"Blacklisted by {mod_name}\nNote: {reason_text}", Color.dark_grey(), interaction)
                
                success = False
                try: 
                    await user.send(embed=Embed(title="Appeal Denied", description=f"Your appeal for **{interaction.guild.name}** has been denied and you are blocked from appealing again.\n\n**Reason:** {reason_text}", color=Color.red()))
                    success = True
                except: pass
                
                if not success: await self.fallback_dm_edit(interaction, f"Appeal DENIED & BLOCKED by {mod_name}: {reason_text}", Color.dark_grey())

        except Exception as e:
            await interaction.followup.send(f"Error processing decision: {e}", ephemeral=True)

class StaffAppealView(View):
    def __init__(self, cog, user_id, appeal_id):
        super().__init__(timeout=None) # Persistent
        self.cog = cog
        self.user_id = int(user_id)
        self.appeal_id = appeal_id
        
        self.modlogs_btn = Button(label="Modlogs", style=ButtonStyle.primary, custom_id=f"app:logs:{appeal_id}:{user_id}")
        self.approve_btn = Button(label="Approve", style=ButtonStyle.success, custom_id=f"app:approve:{appeal_id}:{user_id}")
        self.deny_btn = Button(label="Deny", style=ButtonStyle.danger, custom_id=f"app:deny:{appeal_id}:{user_id}")
        self.deny_blk_btn = Button(label="Deny & Blacklist", style=ButtonStyle.danger, custom_id=f"app:block:{appeal_id}:{user_id}")
        self.dismiss_btn = Button(label="Dismiss", style=ButtonStyle.secondary, custom_id=f"app:dismiss:{appeal_id}")
        
        self.modlogs_btn.callback = self.logs_cb
        self.approve_btn.callback = self.approve_cb
        self.deny_btn.callback = self.deny_cb
        self.deny_blk_btn.callback = self.block_cb
        self.dismiss_btn.callback = self.dismiss_cb
        
        self.add_item(self.modlogs_btn)
        self.add_item(self.approve_btn)
        self.add_item(self.deny_btn)
        self.add_item(self.deny_blk_btn)
        self.add_item(self.dismiss_btn)

    async def get_user(self, interaction):
        return interaction.guild.get_member(self.user_id) or await self.cog.bot.fetch_user(self.user_id)

    async def logs_cb(self, interaction: Interaction):
        user = await self.get_user(interaction)
        await self.cog._display_modlogs(interaction, user, ephemeral=True)

    async def approve_cb(self, interaction: Interaction):
        await interaction.response.send_modal(AppealDecisionModal(self.cog, self.user_id, self.appeal_id, "APPROVE", self))

    async def deny_cb(self, interaction: Interaction):
        await interaction.response.send_modal(AppealDecisionModal(self.cog, self.user_id, self.appeal_id, "DENY", self))

    async def block_cb(self, interaction: Interaction):
        await interaction.response.send_modal(AppealDecisionModal(self.cog, self.user_id, self.appeal_id, "BLOCK", self))

    async def dismiss_cb(self, interaction: Interaction):
        await interaction.message.delete()

async def DisableAppealButtons(view, text, color, interaction):
    for item in view.children:
        item.disabled = True
    
    embed = interaction.message.embeds[0]
    embed.color = color
    embed.add_field(name="Resolution", value=text, inline=False)
    
    await interaction.message.edit(embed=embed, view=view)


# ────────────────────────────────────────────────────────────────────────────────
# Cog
# ────────────────────────────────────────────────────────────────────────────────

class ModerationLogsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = DatabaseManager("data/moderation_logs.db")

    async def cog_load(self):
        # Create Tables
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS appeals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                user_name TEXT,
                reason TEXT,
                status TEXT, -- PENDING, APPROVED, DENIED, BLACKLISTED
                timestamp INTEGER,
                moderator_id INTEGER,
                moderator_name TEXT
            )
        """)
        # Register Persistent Views if needed
        # Since we use global custom_ids for staff view, we might not strictly need add_view IF we load it on restart?
        # But for the DM button "ban_appeal_btn", we need to listen.
        self.bot.add_view(BanAppealView(self.bot, None))

    async def get_appeal_status(self, user_id):
        row = await self.db.fetchrow("SELECT status FROM appeals WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,))
        return row[0] if row else None

    async def create_appeal(self, user, reason):
        ts = int(datetime.utcnow().timestamp())
        await self.db.execute("INSERT INTO appeals (user_id, user_name, reason, status, timestamp) VALUES (?, ?, ?, ?, ?)", 
                              (user.id, user.name, reason, "PENDING", ts))
        
        # Post to Channel
        chan = self.bot.get_channel(1299506206658002954)
        if chan:
            row = await self.db.fetchrow("SELECT id FROM appeals WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user.id,))
            app_id = row[0]
            
            embed = Embed(title="🚨 Ban Appeal Received", color=Color.orange(), timestamp=datetime.utcnow())
            embed.set_thumbnail(url=user.display_avatar.url)
            embed.add_field(name="User", value=f"{user.mention} (`{user.id}`)", inline=True)
            embed.add_field(name="Appeal ID", value=str(app_id), inline=True)
            embed.add_field(name="Appeal Reason", value=f"```\n{reason}\n```", inline=False)
            
            view = StaffAppealView(self, user.id, app_id)
            await chan.send(embed=embed, view=view)

    async def update_appeal_status(self, appeal_id, status, moderator):
        await self.db.execute("UPDATE appeals SET status = ?, moderator_id = ?, moderator_name = ? WHERE id = ?", 
                              (status, moderator.id, moderator.name, appeal_id))

    # ... Existing DB methods ...

    async def cog_load(self):
        # Create Tables
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS appeals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                user_name TEXT,
                reason TEXT,
                status TEXT, -- PENDING, APPROVED, DENIED, BLACKLISTED
                timestamp INTEGER,
                moderator_id INTEGER,
                moderator_name TEXT,
                dm_message_id INTEGER,
                dm_channel_id INTEGER
            )
        """)
        # Migration: Add columns if they don't exist (Quick & Dirty for SQLite)
        try: await self.db.execute("ALTER TABLE appeals ADD COLUMN dm_message_id INTEGER")
        except: pass
        try: await self.db.execute("ALTER TABLE appeals ADD COLUMN dm_channel_id INTEGER")
        except: pass

        self.bot.add_view(BanAppealView(self.bot, None))

    async def get_appeal_status(self, user_id):
        row = await self.db.fetchrow("SELECT status FROM appeals WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,))
        return row[0] if row else None

    async def create_appeal(self, user, reason, dm_msg_id=None, dm_chan_id=None):
        ts = int(datetime.utcnow().timestamp())
        await self.db.execute(
            "INSERT INTO appeals (user_id, user_name, reason, status, timestamp, dm_message_id, dm_channel_id) VALUES (?, ?, ?, ?, ?, ?, ?)", 
            (user.id, user.name, reason, "PENDING", ts, dm_msg_id, dm_chan_id)
        )
        
        # Post to Channel
        chan = self.bot.get_channel(1299506206658002954)
        if chan:
            row = await self.db.fetchrow("SELECT id FROM appeals WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user.id,))
            app_id = row[0]
            
            embed = Embed(title="🚨 Ban Appeal Received", color=Color.orange(), timestamp=datetime.utcnow())
            embed.set_thumbnail(url=user.display_avatar.url)
            embed.add_field(name="User", value=f"{user.mention} (`{user.id}`)", inline=True)
            embed.add_field(name="Appeal ID", value=str(app_id), inline=True)
            embed.add_field(name="Appeal Reason", value=f"```\n{reason}\n```", inline=False)
            
            view = StaffAppealView(self, user.id, app_id)
            # Send with Role Ping (On Duty)
            await chan.send(content="<@&1301644329231581235>", embed=embed, view=view)

    async def update_appeal_status(self, appeal_id, status, moderator):
        await self.db.execute("UPDATE appeals SET status = ?, moderator_id = ?, moderator_name = ? WHERE id = ?", 
                              (status, moderator.id, moderator.name, appeal_id))

    async def archive_appeals(self, user_id):
        # Set previous finalized appeals to ARCHIVED so they don't block new ones
        # We preserve BLACKLISTED status
        await self.db.execute("UPDATE appeals SET status = 'ARCHIVED' WHERE user_id = ? AND status IN ('APPROVED', 'DENIED')", (user_id,))

    async def fetch_user_logs(self, user_id=None, case_type=None, limit=None, search_query=None):
        query = "SELECT id, case_type, user_id, user_name, moderator_id, moderator_name, reason, timestamp FROM moderation_logs"
        params = []
        conds = []
        if user_id: conds.append("user_id = ?"); params.append(user_id)
        if case_type: conds.append("case_type = ?"); params.append(case_type)
        if search_query: conds.append("reason LIKE ?"); params.append(f"%{search_query}%")
        
        if conds: query += " WHERE " + " AND ".join(conds)
        query += " ORDER BY timestamp DESC"
        if limit: query += f" LIMIT {limit}"

        rows = await self.db.fetchall(query, tuple(params))
        results = []
        for row in rows:
            results.append({
                "id": row[0], "case_type": row[1], "user_id": row[2], "user_name": row[3],
                "moderator_id": row[4], "moderator": row[5] or "Unknown", "reason": row[6],
                "timestamp": row[7]
            })
        return results

    async def update_log_reason(self, log_id: int, new_reason: str):
        await self.db.execute("UPDATE moderation_logs SET reason = ? WHERE id = ?", (new_reason, log_id))

    async def delete_log(self, log_id):
        await self.db.execute("DELETE FROM moderation_logs WHERE id = ?", (log_id,))

    async def save_note_async(self, case_type, user_id, user_name, moderator_id, moderator_name, text, timestamp):
        try:
            await self.db.execute(
                "INSERT INTO moderation_logs (case_type, user_id, user_name, moderator_id, moderator_name, length, reason, timestamp) VALUES (?,?,?,?,?,?,?,?)",
                (case_type, user_id, user_name, moderator_id, moderator_name, None, text, timestamp)
            )
        except Exception as e:
            if "too big" in str(e).lower():
                 text = text[:8000] + "..."
                 await self.db.execute(
                    "INSERT INTO moderation_logs (case_type, user_id, user_name, moderator_id, moderator_name, length, reason, timestamp) VALUES (?,?,?,?,?,?,?,?)",
                    (case_type, user_id, user_name, moderator_id, moderator_name, None, text, timestamp)
                )
            else: raise e

    async def post_log(self, interaction, log_type, user, victim, reason="None", length="indefinite", action="add"):
        chan = self.bot.get_channel(1184998625055604866) or await self.bot.fetch_channel(1184998625055604866)
        
        # Determine Color
        color = Color.blue()
        lt = log_type.lower()
        if "ban" in lt: color = Color(0xe74c3c) # Red
        elif "kick" in lt: color = Color(0xe67e22) # Orange
        elif "mute" in lt or "timeout" in lt: color = Color(0xe67e22)
        elif "warn" in lt: color = Color(0xf1c40f) # Gold
        
        # Fetch detailed user object for avatar/creation date if needed
        real_victim = victim
        if isinstance(victim, (discord.Object, int, str)):
            try:
                vid = victim.id if hasattr(victim, 'id') else int(victim)
                real_victim = interaction.guild.get_member(vid) or await self.bot.fetch_user(vid)
            except:
                real_victim = None

        embed = Embed(color=color, timestamp=interaction.created_at)
        
        # Author Line
        embed.set_author(name=f"ModLog | {action.capitalize()} {log_type}", icon_url=user.display_avatar.url)
        
        # Thumbnail (Target Avatar)
        if real_victim:
            embed.set_thumbnail(url=real_victim.display_avatar.url)

        # Fields
        # 1. Target
        if real_victim:
            target_desc = f"{real_victim.mention}\n`{real_victim.id}`"
            if hasattr(real_victim, "created_at"):
                target_desc += f"\n📅 Created <t:{int(real_victim.created_at.timestamp())}:R>"
            if hasattr(real_victim, "joined_at") and real_victim.joined_at:
                 target_desc += f"\n📥 Joined <t:{int(real_victim.joined_at.timestamp())}:R>"
            
            embed.add_field(name="👤 Target User", value=target_desc, inline=True)
        else:
            # Fallback for ID only
            vid = victim.id if hasattr(victim, 'id') else victim
            embed.add_field(name="👤 Target User", value=f"User ID: `{vid}`", inline=True)

        # 2. Moderator
        embed.add_field(name="🛡️ Moderator", value=f"{user.mention}\n`{user.id}`", inline=True)
        
        # 3. Reason (with formatting)
        fmt_reason = reason
        if len(fmt_reason) > 1000: fmt_reason = fmt_reason[:997] + "..."
        # Use ansi formatting for consistency or just code block
        embed.add_field(name="📝 Reason", value=f"```\n{fmt_reason}\n```", inline=False)
        
        # 4. Duration if applicable
        if length and length != "indefinite":
             embed.add_field(name="⏳ Duration", value=f"`{length}`", inline=True)

        embed.set_footer(text=f"Logged by {interaction.guild.name} • Case ID: {int(interaction.created_at.timestamp())}")
        
        await chan.send(embed=embed)

    # --- COMMAND GROUPS ---
    user_group = app_commands.Group(name="user", description="View user moderation logs")
    ban_group = app_commands.Group(name="ban", description="Manage bans securely")

    @ban_group.command(name="add", description="Ban a user from the server")
    @app_commands.check(is_hstaff)
    @app_commands.describe(
        user="The user to ban (Mention or ID)",
        reason="Reason for the ban",
        duration="Duration (e.g. 1d, 1w) - Logging only currently",
        proof="Attachment or link to proof",
        hack="Force ban by ID even if not in server (Safety checks still apply)",
        soft="Softban (Ban + Unban to delete messages)",
        purge_days="Days of messages to delete (0-7, default 0)",
        dm="Send a DM to the user (Default: True)"
    )
    async def ban_add(self, interaction: Interaction, user: discord.User, reason: str = "No reason provided", 
                      duration: str = None, proof: str = None, hack: bool = False, 
                      soft: bool = False, purge_days: int = 0, dm: bool = True):
        
        await interaction.response.defer()
        
        # 1. RESOLVE TARGET
        # We need the Member object if they are in the guild to do hierarchy checks
        member_target = interaction.guild.get_member(user.id)
        
        # 2. SAFETY CHECKS (CRITICAL)
        # A. Self Ban
        if user.id == interaction.user.id:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> You cannot ban yourself.", color=Color.red()), ephemeral=True)
        
        # B. Owner/Bot Protection
        if user.id == interaction.guild.owner_id or user.id == 1125935493029310595: # Bot Owner ID Hardcoded safety
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> You cannot ban the Server Owner or Bot Owner.", color=Color.red()), ephemeral=True)

        # C. Hierarchy & Staff Immunity (Only if they are in the server)
        if member_target:
            # C1. Staff Immunity: If target is Staff, Caller MUST be Admin
            is_target_staff = any(r.id in [
                get_role_id("eman"), get_role_id("ticket_master"), get_role_id("mod"), 
                get_role_id("senior_staff"), get_role_id("specialist"), get_role_id("mod2"),
                get_role_id("ticketmaster_trial")
            ] for r in member_target.roles)
            
            if is_target_staff and not interaction.user.guild_permissions.administrator:
                 return await interaction.followup.send(embed=Embed(description="⛔ **Permission Denied**: You cannot ban another staff member.", color=Color.red()), ephemeral=True)

            # C2. Role Hierarchy: Caller vs Target
            # Allow Guild Owner to ban anyone (except themselves, handled above)
            if interaction.user.id != interaction.guild.owner_id:
                if interaction.user.top_role <= member_target.top_role:
                    return await interaction.followup.send(embed=Embed(description="⛔ **Hierarchy Error**: You cannot ban someone with a higher or equal role to you.", color=Color.red()), ephemeral=True)

            # C3. Bot Hierarchy: Bot vs Target
            if interaction.guild.me.top_role <= member_target.top_role:
                 return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> **Bot Hierarchy Error**: I cannot ban this user because their role is higher than or equal to mine.", color=Color.red()), ephemeral=True)

        # 3. DM LOGIC
        # Archive old appeals (Reset state for new ban)
        await self.archive_appeals(user.id)

        if dm and not member_target and not hack:
             pass # Can't DM a user not in server usually, or hackban implies we don't care interactively
        
        if dm and member_target: # Only DM if we can see them
             try:
                dm_embed = Embed(
                    title="⛔ OFFICIAL BAN NOTICE", 
                    description=f"You have been **BANNED** from **{interaction.guild.name}**.", 
                    color=Color(0x992d22), # Dark Red
                    timestamp=datetime.now()
                )
                # ANSI Red Reason
                dm_embed.add_field(name="Reason", value=f"```ansi\n\u001b[0;31m{reason}\u001b[0m\n```", inline=False)
                
                dm_embed.add_field(name="Appeal", value="Appeals before 6 months time are auto rejected, unless your account was hacked.", inline=False)
                
                if duration:
                    dm_embed.add_field(name="Duration", value=f"{duration}", inline=True)
                
                dm_embed.set_footer(text="Your access to the server has been revoked.")
                if interaction.guild.icon:
                    dm_embed.set_thumbnail(url=interaction.guild.icon.url)
                
                view = BanAppealView(self.bot, user.id)
                await user.send(embed=dm_embed, view=view)
             except:
                 pass # DMs closed

        # 4. EXECUTE BAN
        try:
            # Prepare delete_message_days
            days = max(0, min(7, purge_days))
            
            await interaction.guild.ban(user, reason=f"{reason} | By: {interaction.user}", delete_message_days=days)
            
            action_text = "Softbanned" if soft else "Banned"
            if soft:
                await interaction.guild.unban(user, reason="Softban cleanup")
            
            # 5. LOGGING
            ts = int(datetime.now().timestamp())
            await self.save_note_async("Ban", str(user.id), user.name, str(interaction.user.id), interaction.user.name, reason, ts)
            
            # Post to Modlog
            await self.post_log(interaction, "Ban", interaction.user, user, reason, length=duration, action="issued")
            
            # Confirmation (Rich Embed like Warn)
            confirm_embed = Embed(
                color=Color(0x992d22), # Dark Red
                timestamp=datetime.now()
            )
            confirm_embed.set_author(name=f"Ban Issued | User {action_text}", icon_url=user.display_avatar.url)
            confirm_embed.set_thumbnail(url=user.display_avatar.url)
            
            confirm_embed.add_field(name="👤 User", value=f"{user.mention}\n`{user.id}`", inline=True)
            confirm_embed.add_field(name="🛡️ Moderator", value=f"{interaction.user.mention}", inline=True)
            
            # ANSI Red Reason
            confirm_embed.add_field(name="📝 Reason", value=f"```ansi\n\u001b[0;31m{reason}\u001b[0m\n```", inline=False)
            
            if duration:
                confirm_embed.add_field(name="⏳ Duration", value=f"`{duration}`", inline=True)
            if proof:
                 confirm_embed.add_field(name="Proof", value=f"[Link]({proof})", inline=True)

            confirm_embed.set_footer(text="Moderation System")
            
            await interaction.followup.send(embed=confirm_embed)

        except Exception as e:
            await interaction.followup.send(f"❌ Failed to ban user: {e}")

    @ban_group.command(name="remove", description="Unban a user from the server")
    @app_commands.check(is_hstaff)
    @app_commands.describe(user="The user (ID) to unban", reason="Reason for unban")
    async def ban_remove(self, interaction: Interaction, user: discord.User, reason: str = "Pardon"):
        await interaction.response.defer()
        
        try:
            await interaction.guild.unban(user, reason=f"{reason} | By: {interaction.user}")
            
            # Log
            await self.post_log(interaction, "Ban", interaction.user, user, reason, action="revoked")
            
            # Rich Confirmation Embed (Green for Unban)
            confirm_embed = Embed(
                color=Color(0x2ecc71), # Green
                timestamp=datetime.now()
            )
            confirm_embed.set_author(name="Unban Issued | Ban Revoked", icon_url=user.display_avatar.url)
            confirm_embed.set_thumbnail(url=user.display_avatar.url)
            
            confirm_embed.add_field(name="👤 User", value=f"{user.mention}\n`{user.id}`", inline=True)
            confirm_embed.add_field(name="🛡️ Moderator", value=f"{interaction.user.mention}", inline=True)
            
            # ANSI Green Reason
            confirm_embed.add_field(name="📝 Reason", value=f"```ansi\n\u001b[0;32m{reason}\u001b[0m\n```", inline=False)
            
            confirm_embed.set_footer(text="Moderation System")

            await interaction.followup.send(embed=confirm_embed)
        except discord.NotFound:
             await interaction.followup.send(f"❌ User is not banned.", ephemeral=True)
        except Exception as e:
             await interaction.followup.send(f"❌ Failed to unban: {e}") 


    async def _display_modlogs(self, interaction: Interaction, user: discord.User, ephemeral: bool = False):
        await interaction.response.defer(ephemeral=ephemeral) 

        # Determine if Restricted View (Ticketmaster Only)
        tm_role_id = get_role_id("ticket_master")
        tm_trial_role_id = get_role_id("ticketmaster_trial")

        # Roles that grant FULL access (Mod, Eman, Senior Staff, Specialist, Mod2)
        full_access_keys = ["eman", "mod", "senior_staff", "specialist", "mod2"]
        full_access_ids = {get_role_id(k) for k in full_access_keys}
        
        user_role_ids = {r.id for r in interaction.user.roles}
        
        is_tm = (tm_role_id in user_role_ids) or (tm_trial_role_id in user_role_ids)
        has_full_access = any(rid in user_role_ids for rid in full_access_ids) or interaction.user.guild_permissions.administrator
        
        restricted = is_tm and not has_full_access
        
        if restricted:
            logs = await self.fetch_user_logs(user.id, case_type="Note", limit=50)
        else:
            logs = await self.fetch_user_logs(user.id, limit=200)

        view = ModlogsLayout(self, logs, user, restricted=restricted)
        await interaction.followup.send(view=view, ephemeral=ephemeral)
        view.message = await interaction.original_response()

    @user_group.command(name="modlogs", description="Show a user's moderation logs")
    @app_commands.check(is_staff)
    async def user_modlogs(self, interaction: Interaction, user: discord.User):
        await self._display_modlogs(interaction, user, ephemeral=False)  # Slash command is NOT ephemeral

    # @user_group.command(name="warnings", description="Shortcut to show warnings")
    # @app_commands.check(is_staff)
    # async def user_warnings(self, interaction: Interaction, user: discord.User):
    #     await interaction.response.defer(ephemeral=True)
    #     logs = await self.fetch_user_logs(user.id, limit=200)
    #     view = ModlogsLayout(self, logs, user)
    #     # Preset filter
    #     view.filter_type = "Warn"
    #     view.apply_filter()
    #     view.update_content()
    #     await interaction.followup.send(view=view, ephemeral=True)
    #     view.message = await interaction.original_response()

    @app_commands.command(name="note", description="Create a note for a user")
    @app_commands.check(is_staff)
    async def note_cmd(self, interaction: Interaction, user: discord.User, text: str):
        try:
            ts = int(datetime.utcnow().timestamp())
            await self.save_note_async("Note", str(user.id), user.name, str(interaction.user.id), interaction.user.name, text, ts)
            
            await interaction.response.send_message(f"<:success:1364819193203261450> Note saved for {user.mention}.", ephemeral=True)
            await self.post_log(interaction, "note", interaction.user, user, text)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)



    
    timeout_group = app_commands.Group(name="timeout", description="Manage timeouts")

    @timeout_group.command(name="add", description="Time a member out from your server")
    @app_commands.check(is_hstaff)
    @app_commands.describe(
        user="The user to timeout",
        duration="Duration (e.g. 1d, 1h 30m)",
        reason="Reason for the timeout",
        proof="Screenshot or image that is considered proof",
        dm="DM the user upon timing them out (Default: True)"
    )
    async def timeout_add(self, interaction: Interaction, user: discord.Member, duration: str, reason: str = "None", proof: str = None, dm: bool = True):
        await interaction.response.defer()
        
        # 1. PARSE DURATION
        dt = parse_duration(duration)
        if not dt:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> Invalid duration format. Use `1d`, `1h`, `10m`, etc.", color=Color.red()), ephemeral=True)
        
        # 2. SAFETY CHECKS
        # A. Self
        if user.id == interaction.user.id:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> You cannot timeout yourself.", color=Color.red()), ephemeral=True)
        
        # B. Owner/Bot Owner
        if user.id == interaction.guild.owner_id or user.id == 1125935493029310595:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> You cannot timeout the Owner.", color=Color.red()), ephemeral=True)
        
        # C. Staff Immunity: If target is Staff, Caller MUST be Admin
        is_target_staff = any(r.id in [
            get_role_id("eman"), get_role_id("ticket_master"), get_role_id("mod"), 
            get_role_id("senior_staff"), get_role_id("specialist"), get_role_id("mod2")
        ] for r in user.roles)
        
        if is_target_staff and not interaction.user.guild_permissions.administrator:
             return await interaction.followup.send(embed=Embed(description="⛔ **Permission Denied**: You cannot timeout another staff member.", color=Color.red()), ephemeral=True)

        # D. Hierarchy
        if interaction.user.id != interaction.guild.owner_id:
            if interaction.user.top_role <= user.top_role:
                 return await interaction.followup.send(embed=Embed(description="⛔ **Hierarchy Error**: You cannot timeout someone with a higher or equal role to you.", color=Color.red()), ephemeral=True)
        
        if interaction.guild.me.top_role <= user.top_role:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> **Bot Hierarchy Error**: I cannot timeout this user.", color=Color.red()), ephemeral=True)

        # 3. DM LOGIC
        if dm:
             try:
                dm_embed = Embed(
                    title="⛔ OFFICIAL TIMEOUT NOTICE", 
                    description=f"You have been **TIMED OUT** in **{interaction.guild.name}**.", 
                    color=Color(0xe67e22), # Orange
                    timestamp=datetime.now()
                )
                # ANSI Red Reason (Severe)
                dm_embed.add_field(name="Reason", value=f"```ansi\n\u001b[0;31m{reason}\u001b[0m\n```", inline=False)
                dm_embed.add_field(name="Duration", value=f"`{duration}`", inline=True)
                
                dm_embed.set_footer(text="Your ability to chat has been temporarily restricted.")
                if interaction.guild.icon:
                    dm_embed.set_thumbnail(url=interaction.guild.icon.url)
                
                await user.send(embed=dm_embed)
             except:
                 pass

        # 4. EXECUTE
        try:
            await user.timeout(dt, reason=f"{reason} | By: {interaction.user}")
            
            # 5. LOGGING
            await self.post_log(interaction, "Timeout", interaction.user, user, reason, length=duration, action="issued")
            
            # Confirmation
            confirm_embed = Embed(
                color=Color(0xe67e22), # Orange
                timestamp=datetime.now()
            )
            confirm_embed.set_author(name=f"Timeout Issued", icon_url=user.display_avatar.url)
            confirm_embed.set_thumbnail(url=user.display_avatar.url)
            
            confirm_embed.add_field(name="👤 User", value=f"{user.mention}\n`{user.id}`", inline=True)
            confirm_embed.add_field(name="🛡️ Moderator", value=f"{interaction.user.mention}", inline=True)
            
            # ANSI Red Reason
            confirm_embed.add_field(name="📝 Reason", value=f"```ansi\n\u001b[0;31m{reason}\u001b[0m\n```", inline=False)
            confirm_embed.add_field(name="⏳ Duration", value=f"`{duration}`", inline=True)
            
            if proof:
                 confirm_embed.add_field(name="Proof", value=f"[Link]({proof})", inline=True)

            confirm_embed.set_footer(text="Moderation System")
            
            await interaction.followup.send(embed=confirm_embed)
            
        except Exception as e:
            await interaction.followup.send(f"❌ Failed to timeout user: {e}")

    @timeout_group.command(name="remove", description="Remove the timeout from a member")
    @app_commands.check(is_hstaff)
    @app_commands.describe(user="The user to untimeout", reason="Reason for removal", dm="DM the user (Default: True)")
    async def timeout_remove(self, interaction: Interaction, user: discord.Member, reason: str = "Pardon", dm: bool = True):
        await interaction.response.defer()
        
        try:
            # Check if timed out? Not strictly necessary, un-timeout works anyway usually, but helps context.
            if not user.is_timed_out():
                 return await interaction.followup.send(embed=Embed(description="User is not currently timed out.", color=Color.red()), ephemeral=True)
            
            await user.timeout(None, reason=f"{reason} | By: {interaction.user}")
            
            # DM
            if dm:
                try:
                    dm_embed = Embed(
                        title="Timeout Removed", 
                        description=f"Your timeout in **{interaction.guild.name}** has been removed.", 
                        color=Color(0x2ecc71), # Green
                        timestamp=datetime.now()
                    )
                    dm_embed.add_field(name="Reason", value=f"```ansi\n\u001b[0;32m{reason}\u001b[0m\n```", inline=False)
                    if interaction.guild.icon: dm_embed.set_thumbnail(url=interaction.guild.icon.url)
                    await user.send(embed=dm_embed)
                except: pass

            # Log
            await self.post_log(interaction, "Untimeout", interaction.user, user, reason, action="revoked")
            
            # Confirmation
            confirm_embed = Embed(
                color=Color(0x2ecc71), # Green
                timestamp=datetime.now()
            )
            confirm_embed.set_author(name="Timeout Removed", icon_url=user.display_avatar.url)
            confirm_embed.set_thumbnail(url=user.display_avatar.url)
            
            confirm_embed.add_field(name="👤 User", value=f"{user.mention}\n`{user.id}`", inline=True)
            confirm_embed.add_field(name="🛡️ Moderator", value=f"{interaction.user.mention}", inline=True)
            confirm_embed.add_field(name="📝 Reason", value=f"```ansi\n\u001b[0;32m{reason}\u001b[0m\n```", inline=False)
            
            confirm_embed.set_footer(text="Moderation System")
            
            await interaction.followup.send(embed=confirm_embed)

        except Exception as e:
            await interaction.followup.send(f"❌ Failed to remove timeout: {e}")

    @app_commands.command(name="kick", description="Kick a member from your server")
    @app_commands.check(is_hstaff)
    @app_commands.describe(
        user="The user to kick",
        reason="Reason for the kick",
        proof="Screenshot or image that is considered proof",
        dm="DM the user before kicking (Default: True)"
    )
    async def kick_add(self, interaction: Interaction, user: discord.Member, reason: str = "None", proof: str = None, dm: bool = True):
        await interaction.response.defer()

        # 1. SAFETY CHECKS
        # A. Self
        if user.id == interaction.user.id:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> You cannot kick yourself.", color=Color.red()), ephemeral=True)
        
        # B. Owner/Bot Owner
        if user.id == interaction.guild.owner_id or user.id == 1125935493029310595:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> You cannot kick the Owner.", color=Color.red()), ephemeral=True)
        
        # C. Staff Immunity
        is_target_staff = any(r.id in [
            get_role_id("eman"), get_role_id("ticket_master"), get_role_id("mod"), 
            get_role_id("senior_staff"), get_role_id("specialist"), get_role_id("mod2")
        ] for r in user.roles)
        
        if is_target_staff and not interaction.user.guild_permissions.administrator:
             return await interaction.followup.send(embed=Embed(description="⛔ **Permission Denied**: You cannot kick another staff member.", color=Color.red()), ephemeral=True)

        # D. Hierarchy
        if interaction.user.id != interaction.guild.owner_id:
            if interaction.user.top_role <= user.top_role:
                 return await interaction.followup.send(embed=Embed(description="⛔ **Hierarchy Error**: You cannot kick someone with a higher or equal role to you.", color=Color.red()), ephemeral=True)
        
        if interaction.guild.me.top_role <= user.top_role:
             return await interaction.followup.send(embed=Embed(description="<:cancel:1364819269040345180> **Bot Hierarchy Error**: I cannot kick this user.", color=Color.red()), ephemeral=True)

        # 2. DM LOGIC
        if dm:
             try:
                dm_embed = Embed(
                    title="⛔ OFFICIAL KICK NOTICE", 
                    description=f"You have been **KICKED** from **{interaction.guild.name}**.", 
                    color=Color(0xe67e22), # Orange
                    timestamp=datetime.now()
                )
                dm_embed.add_field(name="Reason", value=f"```ansi\n\u001b[0;31m{reason}\u001b[0m\n```", inline=False)
                
                dm_embed.set_footer(text="You may rejoin if you have a invite link.")
                if interaction.guild.icon:
                    dm_embed.set_thumbnail(url=interaction.guild.icon.url)
                
                await user.send(embed=dm_embed)
             except:
                 pass

        # 3. EXECUTE
        try:
            await user.kick(reason=f"{reason} | By: {interaction.user}")
            
            # 4. LOGGING
            await self.post_log(interaction, "Kick", interaction.user, user, reason, action="kicked")
            
            # Confirmation
            confirm_embed = Embed(
                color=Color(0xe67e22), # Orange
                timestamp=datetime.now()
            )
            confirm_embed.set_author(name=f"Kick Issued", icon_url=user.display_avatar.url)
            confirm_embed.set_thumbnail(url=user.display_avatar.url)
            
            confirm_embed.add_field(name="👤 User", value=f"{user.mention}\n`{user.id}`", inline=True)
            confirm_embed.add_field(name="🛡️ Moderator", value=f"{interaction.user.mention}", inline=True)
            
            confirm_embed.add_field(name="📝 Reason", value=f"```ansi\n\u001b[0;31m{reason}\u001b[0m\n```", inline=False)
            
            if proof:
                 confirm_embed.add_field(name="Proof", value=f"[Link]({proof})", inline=True)

            confirm_embed.set_footer(text="Moderation System")
            
            await interaction.followup.send(embed=confirm_embed)
            
        except Exception as e:
            await interaction.followup.send(f"❌ Failed to kick user: {e}")

    @app_commands.command(name="warn", description="Warn a user")
    @app_commands.check(is_hstaff)
    async def warn_cmd(self, interaction: Interaction, user: discord.User, reason: str):
        # 1. RESOLVE & SAFETY CHECKS (Standardized with Ban)
        # We need the Member object if they are in the guild to do hierarchy checks
        member_target = interaction.guild.get_member(user.id)
        
        # A. Self Warn
        if user.id == interaction.user.id:
             return await interaction.response.send_message(embed=Embed(description="<:cancel:1364819269040345180> You cannot warn yourself.", color=Color.red()), ephemeral=True)
             
        # B. Owner/Bot Protection
        if user.id == interaction.guild.owner_id or user.id == 1125935493029310595:
             return await interaction.response.send_message(embed=Embed(description="<:cancel:1364819269040345180> You cannot warn the Server Owner or Bot Owner.", color=Color.red()), ephemeral=True)

        if hasattr(user, "guild_permissions") and user.guild_permissions.administrator:
            return await interaction.response.send_message(embed=Embed(description="<:cancel:1364819269040345180> Cannot warn an administrator.", color=Color.red()), ephemeral=True)

        # C. Hierarchy & Staff Immunity
        # REMOVED: Users can warn anyone except Administrators (handled above).
        # if member_target:
        #     pass

        await interaction.response.defer(ephemeral=False)
        ts = int(datetime.now().timestamp())
        
        # 1. Save to Database
        await self.save_note_async("Warn", str(user.id), user.name, str(interaction.user.id), interaction.user.name, reason, ts)
        
        # 2. Fetch Stats (Total Warnings)
        # We fetch stats AFTER saving so the count includes the current one
        logs = await self.fetch_user_logs(user.id, case_type="Warn")
        warn_count = len(logs)
        latest_case_id = logs[0]['id'] if logs else "N/A" # Should be the one we just added

        # 3. Notify User (DM)
        try:
            dm_embed = Embed(
                title="⚠️ OFFICIAL WARNING RECEIVED", 
                description=f"You have received a formal warning in **{interaction.guild.name}** for your behavior.", 
                color=Color.red(),
                timestamp=datetime.now()
            )
            dm_embed.add_field(name="Reason", value=f"```ansi\n\u001b[0;33m{reason}\u001b[0m\n```", inline=False)
            dm_embed.add_field(name="Current Status", value=f"You now have **{warn_count}** active warnings.\n*Further violations may result in a mute or ban.*", inline=False)
            if interaction.guild.icon:
                dm_embed.set_thumbnail(url=interaction.guild.icon.url)
            dm_embed.set_footer(text="This action has been logged.")
            await user.send(embed=dm_embed)
        except: 
            pass # User might have DMs off
        
        # 4. Confirmation Embed (Public/Channel)
        # Using a clean, professional aesthetic
        confirm_embed = Embed(
            color=Color.gold(),
            timestamp=datetime.now()
        )
        
        # Header Area
        confirm_embed.set_author(name=f"Warning Issued | Case #{latest_case_id}", icon_url="https://cdn.discordapp.com/attachments/1300248365237403668/1462219045897109574/image.png") # Placeholder generic warning icon or use bot avatar
        confirm_embed.set_thumbnail(url=user.display_avatar.url)
        
        # Top Row: Metrics
        confirm_embed.add_field(name="👤 User", value=f"{user.mention}\n`{user.id}`", inline=True)
        confirm_embed.add_field(name="🛡️ Moderator", value=f"{interaction.user.mention}", inline=True)
        confirm_embed.add_field(name="📊 Count", value=f"**{warn_count}**", inline=True)
        
        # Main Content: Reason
        # Wrap in code block for 'impact' and distinct look
        # \u001b[0;33m is ANSI Yellow
        confirm_embed.add_field(name="📝 Reason", value=f"```ansi\n\u001b[0;33m{reason}\u001b[0m\n```", inline=False)
        
        confirm_embed.set_footer(text="Moderation System")

        await interaction.followup.send(embed=confirm_embed)
        
        # 5. Log to Channel
        await self.post_log(interaction, "Warn", interaction.user, user, reason, action="issue")

    # --- CONTEXT MENUS (Moved outside class) ---

# --- Module Level Context Menus ---

@app_commands.context_menu(name="View Modlogs")
@app_commands.check(is_staff)
async def ctx_view_modlogs_user(interaction: Interaction, user: discord.Member):
    cog = interaction.client.get_cog("ModerationLogsCog")
    if cog:
        await cog._display_modlogs(interaction, user, ephemeral=True)  # Context menu IS ephemeral
    else:
        await interaction.response.send_message("<:cancel:1364819269040345180> Cog not loaded.", ephemeral=True)

@app_commands.context_menu(name="View Modlogs")
@app_commands.check(is_staff)
async def ctx_view_modlogs_msg(interaction: Interaction, message: discord.Message):
    cog = interaction.client.get_cog("ModerationLogsCog")
    if cog:
        await cog._display_modlogs(interaction, message.author, ephemeral=True)  # Context menu IS ephemeral
    else:
        await interaction.response.send_message("<:cancel:1364819269040345180> Cog not loaded.", ephemeral=True)

@app_commands.context_menu(name="Add Note")
@app_commands.check(is_staff)
async def ctx_add_note_user(interaction: Interaction, user: discord.Member):
    cog = interaction.client.get_cog("ModerationLogsCog")
    if cog:
        # NoteModal requires (bot, cog, user)
        # We can pass interaction.client as bot
        await interaction.response.send_modal(NoteModal(interaction.client, cog, user))
    else:
        await interaction.response.send_message("<:cancel:1364819269040345180> Cog not loaded.", ephemeral=True)

@app_commands.context_menu(name="Add Note")
@app_commands.check(is_staff)
async def ctx_add_note_msg(interaction: Interaction, message: discord.Message):
    cog = interaction.client.get_cog("ModerationLogsCog")
    if cog:
        await interaction.response.send_modal(NoteModal(interaction.client, cog, message.author))
    else:
        await interaction.response.send_message("<:cancel:1364819269040345180> Cog not loaded.", ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(ModerationLogsCog(bot))
    # Register context menus
    bot.tree.add_command(ctx_view_modlogs_user)
    bot.tree.add_command(ctx_view_modlogs_msg)
    bot.tree.add_command(ctx_add_note_user)
    bot.tree.add_command(ctx_add_note_msg)
