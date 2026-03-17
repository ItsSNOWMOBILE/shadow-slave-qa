import io
import time

import aiohttp
import discord
from discord.ext import commands
from discord import app_commands
from datetime import timedelta
from discord.ui import View, Button, Select, TextInput, Modal, LayoutView, Container, Section, TextDisplay, ActionRow, Thumbnail
from core.config import config
import re

class ReportCreationLayout(LayoutView):
    def __init__(self, author, message, moderation_cog, client):
        super().__init__(timeout=180)
        self.author = author
        self.message = message
        self.moderation_cog = moderation_cog
        self.client = client
        self.update_content()
        
    def update_content(self):
        self.clear_items()
        container = Container(accent_color=discord.Color.red())
        
        # Header
        container.add_item(TextDisplay("# 🚨 Report Message"))
        
        # Message Preview
        content = self.message.content or "*[No Content]*"
        if len(content) > 200: 
            content = content[:197] + "..."
            
        preview_text = f"**Author:** {self.message.author.mention}\n**Content:** {content}"
        if self.message.attachments:
            preview_text += "\n*[Image Attachment]*"
            
        container.add_item(TextDisplay(f"### Message Preview\n{preview_text}"))
        
        # Reason Select
        row = ActionRow()
        reasons = [
            discord.SelectOption(label='Harassment', description='Breaks rule 1: Be Nice', emoji='⚠️'),
            discord.SelectOption(label='Swearing', description='Breaks rule 2: Keep It Family Friendly', emoji='🚫'),
            discord.SelectOption(label='Piracy', description='Breaks rule 3: Pirates will be fed to the sharks', emoji='🏴‍☠️'),
            discord.SelectOption(label='English Only', description='Breaks rule 4: English Only', emoji='🇺🇸'),
            discord.SelectOption(label='Spoiler', description='Breaks rule 5: Spoiler Etiquette', emoji='📕'),
            discord.SelectOption(label='Other', description='Provide your own reason', emoji='❓'),
        ]
        sel = Select(placeholder='Select Reason...', options=reasons, custom_id="report_reason_select")
        sel.callback = self.select_callback
        row.add_item(sel)
        container.add_item(row)
        
        # Cancel Button
        btn_row = ActionRow()
        cancel_btn = Button(label="Cancel", style=discord.ButtonStyle.secondary)
        cancel_btn.callback = self.cancel_callback
        btn_row.add_item(cancel_btn)
        container.add_item(btn_row)
        
        self.add_item(container)

    async def cancel_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            await interaction.message.delete()
        except discord.NotFound:
            pass

    async def select_callback(self, interaction: discord.Interaction):
        try:
            val = interaction.data['values'][0]
        except (KeyError, IndexError):
            return

        if val == "Other":
            await interaction.response.send_modal(self.ReasonModal(self, interaction))
        else:
            await interaction.response.defer(ephemeral=True)
            await self.create_report(interaction, val)

    class ReasonModal(Modal):
        def __init__(self, layout, original_interaction):
            super().__init__(title="Provide a reason")
            self.layout = layout
            self.reason_input = TextInput(
                label="Reason for the report",
                placeholder="Type the reason for your report here...",
                required=True,
                style=discord.TextStyle.paragraph,
            )
            self.add_item(self.reason_input)

        async def on_submit(self, interaction: discord.Interaction):
             await interaction.response.defer(ephemeral=True)
             await self.layout.create_report(interaction, self.reason_input.value)

    async def create_report(self, interaction: discord.Interaction, reason: str):
        try:
            user_id = self.message.author.id
            db = self.moderation_cog.db

            warns_row = await db.fetchrow("SELECT COUNT(*) FROM moderation_logs WHERE user_id = ? AND case_type = 'Warn'", (user_id,))
            warns_count = warns_row[0] if warns_row else 0

            last_warn = await db.fetchrow("SELECT timestamp FROM moderation_logs WHERE user_id = ? AND case_type = 'Warn' ORDER BY timestamp DESC LIMIT 1", (user_id,))
            last_warn_time = f"<t:{last_warn[0]}:R>" if last_warn else "N/A"

            notes_row = await db.fetchrow("SELECT COUNT(*) FROM moderation_logs WHERE user_id = ? AND case_type = 'Note'", (user_id,))
            notes_count = notes_row[0] if notes_row else 0

            report_channel_id = config.get_channel_id("report_channel")
            report_channel = self.author.guild.get_channel(report_channel_id)
            
            reported_message = self.message.content or "*[No Content]*"
            
            file = None
            if len(reported_message) > 1024: 
                f = io.StringIO(reported_message)
                f.seek(0)
                file = discord.File(fp=f, filename="reported_message.txt")

            evidence_links = []
            if self.message.attachments:
                st_id = config.get_channel_id("attachment_storage")
                st_ch = self.author.guild.get_channel(st_id)
                if st_ch:
                    async with aiohttp.ClientSession() as sess:
                        for att in self.message.attachments:
                            try:
                                async with sess.get(att.url) as r:
                                    if r.status == 200:
                                        d = await r.read()
                                        fo = discord.File(io.BytesIO(d), filename=att.filename)
                                        emsg = await st_ch.send(f"Evidence Report {interaction.id}", file=fo)
                                        evidence_links.append(f"[{att.filename}]({emsg.attachments[0].url})")
                            except: pass
            
            rd = {
                'author': self.author,
                'message': self.message,
                'reported_user': self.message.author,
                'warns_count': warns_count,
                'last_warn_time': last_warn_time,
                'notes_count': notes_count,
                'message_content': reported_message,
                'evidence_links': "\n".join(evidence_links) if evidence_links else None,
                'reason': reason
            }
            
            # Use StaffReportLayout with dynamic IDs for persistence
            ping = f"<@&1301644329231581235>"
            staff_view = StaffReportLayout(self.client, report_data=rd, ping_content=ping)
            
            if file:
                await report_channel.send(view=staff_view, file=file)
            else:
                await report_channel.send(view=staff_view)

            resp_emb = discord.Embed(
                title="<a:tick:1187070351574827038> **This message has been flagged and sent to the staff team for review!**",
                color=0x62fc03
            )
            await interaction.followup.send(embed=resp_emb, ephemeral=True)
            
        except Exception as e:
            err_emb = discord.Embed(title="Error", description=str(e), color=0xFF0000)
            await interaction.followup.send(embed=err_emb, ephemeral=True)

class StaffReportLayout(LayoutView):
    def __init__(self, client, report_data=None, ping_content=None):
        super().__init__(timeout=None)
        self.client = client
        self.report_data = report_data
        self.ping_content = ping_content
        self.update_content()
        
    def update_content(self):
        self.clear_items()
        container = Container(accent_color=discord.Color.red())
        
        # Ping Content
        if self.ping_content:
            container.add_item(TextDisplay(self.ping_content))
        
        if self.report_data:
            rd = self.report_data
            
            container.add_item(TextDisplay(f"# 🚨 Report from {rd['author'].display_name}"))
            
            # Member Info Section with Avatar
            u_info = f"**User:** {rd['reported_user'].mention}\n**User ID:** {rd['reported_user'].id}"
            u_stats = f"**Warnings:** {rd['warns_count']} (Last: {rd['last_warn_time']})\n**Notes:** {rd['notes_count']}"
            
            avatar_url = rd['reported_user'].display_avatar.url if rd['reported_user'].display_avatar else None
            # Ensure we have a valid accessory or fallback to TextDisplay? 
            # Assuming display_avatar is always present for Members.
            if avatar_url:
                container.add_item(Section(f"### 👤 Member Info\n{u_info}\n{u_stats}", accessory=Thumbnail(avatar_url)))
            else:
                container.add_item(TextDisplay(f"### 👤 Member Info\n{u_info}\n{u_stats}"))
            
            # Content Section with Jump Button
            content = rd['message_content']
            if len(content) > 800:
                content = content[:797] + "..."
            
            msg_info = f"**Message ID:** {rd['message'].id}\n**Channel:** {rd['message'].channel.mention}"
            
            # Jump Button Accessory
            jump_btn = Button(label="Jump to Message", style=discord.ButtonStyle.link, url=rd['message'].jump_url)
            container.add_item(Section(f"### 💬 Reported Content\n{msg_info}\n```{content}```", accessory=jump_btn))
            
            # Message Actions (Context, Delete)
            uid = self.report_data['reported_user'].id
            mid = self.report_data['message'].id
            cid = self.report_data['message'].channel.id

            msg_actions = ActionRow()
            msg_actions.add_item(Button(label="Context", style=discord.ButtonStyle.secondary, emoji="📜", custom_id=f"rep:ctx:{cid}:{mid}"))
            msg_actions.add_item(Button(label="Delete Message", style=discord.ButtonStyle.danger, custom_id=f"rep:del:{cid}:{mid}"))
            container.add_item(msg_actions)
            
            if rd.get('evidence_links'):
                container.add_item(TextDisplay(f"### 🔒 Evidence Locker\n{rd['evidence_links']}"))
                
            container.add_item(TextDisplay(f"### 📝 Reason\n{rd['reason']}"))
        else:
             # Fallback IDs
            uid = 0
            mid = 0
            cid = 0
        
        # Moderation Actions Row
        mod_actions = ActionRow()
        mod_actions.add_item(Button(label="Mod Logs", style=discord.ButtonStyle.primary, custom_id=f"rep:logs:{uid}"))
        mod_actions.add_item(Button(label="Warn", style=discord.ButtonStyle.danger, custom_id=f"rep:warn:{uid}:{cid}:{mid}"))
        mod_actions.add_item(Button(label="Timeout", style=discord.ButtonStyle.danger, custom_id=f"rep:mute:{uid}:{cid}:{mid}"))
        mod_actions.add_item(Button(label="Dismiss", style=discord.ButtonStyle.secondary, custom_id="rep:dsm"))
        container.add_item(mod_actions)
        
        self.add_item(container)

class ReportMessage(commands.Cog):
    def __init__(self, client):
        self.client = client

    def _check_perms(self, interaction):
        return interaction.user.guild_permissions.moderate_members or interaction.user.id == config.get("bot_owner_id")
    
    def _check_perms_msg(self, interaction):
        return interaction.user.guild_permissions.manage_messages or interaction.user.id == config.get("bot_owner_id")

    async def cog_load(self):
        # We don't register a persistent view because we use a global listener for dynamic custom_ids
        self.report_menu = app_commands.ContextMenu(name="Report", callback=self.report)
        self.client.tree.add_command(self.report_menu)

    def _log_action_to_view(self, view, text):
        timestamp = int(time.time())
        
        # Try to find a Container first
        container = None
        for child in view.children:
             if isinstance(child, Container):
                 container = child
                 break
        
        # If no explicit Container found, assume the view itself holds the items (flattened or direct)
        target = container if container else view
        
        log_item = None
        # target.children should be a list of components
        for item in target.children:
             # TextDisplay uses .content
             if isinstance(item, TextDisplay) and "Action Log" in getattr(item, 'content', ''):
                 log_item = item
                 break
        
        new_entry = f"- {text} <t:{timestamp}:R>"
        
        if log_item:
             # Modifying existing item in place should work if it's the same instance reference
             if getattr(log_item, 'content', None):
                  log_item.content += f"\n{new_entry}"
             else:
                  log_item.content = f"### 📝 Action Log\n{new_entry}"
             
             # If assuming children returned references, we might need to verify modification persists.
             # But for insertion, we MUST rebuild.
             # For safety, let's rebuild even for update if we suspect deep copies, 
             # but TextDisplay content update usually works in place.
        else:
             # Create new. Start of log.
             # Capture existing children
             existing_items = list(target.children)
             
             # Find index to insert. We definitively want it BEFORE the Moderation Buttons.
             # We identify the Mod Actions row by looking for its specific buttons (e.g. Warn, Timeout).
             idx = len(existing_items) # Default len if not found (append)
             
             target_row_index = -1
             for i, item in enumerate(existing_items):
                 if isinstance(item, ActionRow):
                     # Check if this row contains our Mod buttons
                     for child in item.children:
                         cid = getattr(child, "custom_id", "")
                         if cid and any(x in cid for x in ["rep:warn", "rep:mute", "rep:dsm", "rep:logs"]):
                             target_row_index = i
                             break
                 if target_row_index != -1:
                     break
             
             if target_row_index != -1:
                 idx = target_row_index
             else:
                 # Fallback: Insert at end or after Reason if found
                 for i, item in enumerate(existing_items):
                     if isinstance(item, TextDisplay) and "Reason" in getattr(item, 'content', ''):
                         idx = i + 1
                         break
             
             new_log = TextDisplay(f"### 📝 Action Log\n{new_entry}")
             existing_items.insert(idx, new_log)
             
             # Rebuild target container
             # LayoutView or Container both have clear_items/add_item?
             # Container definitely does. LayoutView should too (inherits or similar interface).
             if hasattr(target, 'clear_items') and hasattr(target, 'add_item'):
                 target.clear_items()
                 for item in existing_items:
                     target.add_item(item)
             else:
                 # Fallback if target is weird (though it should change children)
                 # Should not happen given check_container.py output
                 pass

    async def cog_unload(self):
        self.client.tree.remove_command(self.report_menu.name, type=self.report_menu.type)

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type != discord.InteractionType.component:
            return
        
        cid = interaction.data.get("custom_id", "")
        if not cid.startswith("rep:"):
            return

        parts = cid.split(":")
        action = parts[1]

        if action == "logs":
            await self.handle_modlogs(interaction, int(parts[2]))
        elif action == "warn":
            cid = int(parts[3]) if len(parts) > 3 else None
            mid = int(parts[4]) if len(parts) > 4 else None
            await self.handle_warn(interaction, int(parts[2]), cid, mid)
        elif action == "mute":
            cid = int(parts[3]) if len(parts) > 3 else None
            mid = int(parts[4]) if len(parts) > 4 else None
            await self.handle_timeout(interaction, int(parts[2]), cid, mid)
        elif action == "del":
            await self.handle_delete(interaction, int(parts[2]), int(parts[3]))
        elif action == "dsm":
            await self.handle_dismiss(interaction)
        elif action == "ctx":
            await self.handle_context(interaction, int(parts[2]), int(parts[3]))

    async def handle_modlogs(self, interaction, user_id):
        if not self._check_perms(interaction): return await interaction.response.send_message("No permission.", ephemeral=True)
        try:
            user = interaction.guild.get_member(user_id) or await interaction.guild.fetch_member(user_id)
            mod_cog = self.client.get_cog("ModerationLogsCog")
            if mod_cog:
                 await mod_cog._display_modlogs(interaction, user, ephemeral=True)
            else:
                await interaction.response.send_message("Mod cog not loaded.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

    async def handle_warn(self, interaction, user_id, channel_id=None, message_id=None):
        class WarnReasonModal(Modal):
             def __init__(self, target_user, moderation_cog, report_msg, report_cog, msg_content=None):
                 super().__init__(title="Warning Reason")
                 self.target_user = target_user
                 self.moderation_cog = moderation_cog
                 self.report_msg = report_msg
                 self.report_cog = report_cog
                 self.msg_content = msg_content
                 self.reason = TextInput(
                     label="Reason",
                     placeholder="Enter the warning reason…",
                     required=True,
                     style=discord.TextStyle.paragraph,
                 )
                 self.add_item(self.reason)
             async def on_submit(self, inter):
                 try:
                     reason = self.reason.value
                     if self.msg_content:
                         truncated = self.msg_content[:300] + ("..." if len(self.msg_content) > 300 else "")
                         quote = "\n".join(f"> {line}" for line in truncated.split("\n"))
                         reason = f"{reason}\n\n{quote}"
                     await self.moderation_cog.warn_cmd.callback(self.moderation_cog, inter, self.target_user, reason)
                     view = LayoutView.from_message(self.report_msg)
                     self.report_cog._log_action_to_view(view, f"Warned by {inter.user.mention}")
                     await self.report_msg.edit(view=view)
                 except Exception as e:
                     pass

        if not self._check_perms(interaction): return await interaction.response.send_message("No permission.", ephemeral=True)

        msg_content = None
        if channel_id and message_id:
            try:
                ch = interaction.guild.get_channel(channel_id)
                if ch:
                    fetched = await ch.fetch_message(message_id)
                    msg_content = fetched.content or None
            except Exception:
                pass

        try:
            user = interaction.guild.get_member(user_id)
            if user:
                mod_cog = self.client.get_cog("ModerationLogsCog")
                await interaction.response.send_modal(WarnReasonModal(user, mod_cog, interaction.message, self, msg_content))
            else:
                await interaction.response.send_message("User left or not found.", ephemeral=True)
        except Exception as e:
             await interaction.response.send_message(f"Error: {e}", ephemeral=True)

    async def handle_timeout(self, interaction, user_id, channel_id=None, message_id=None):
        class TimeoutReasonModal(Modal):
            def __init__(self, target_user, moderation_cog, report_msg, report_cog, msg_content=None):
                super().__init__(title="Timeout Reason")
                self.target_user = target_user
                self.moderation_cog = moderation_cog
                self.report_msg = report_msg
                self.report_cog = report_cog
                self.msg_content = msg_content
                self.reason = TextInput(
                    label="Reason",
                    placeholder="Enter the timeout reason…",
                    required=True,
                    style=discord.TextStyle.paragraph,
                )
                self.add_item(self.reason)
            async def on_submit(self, inter):
                reason = self.reason.value
                if self.msg_content:
                    truncated = self.msg_content[:300] + ("..." if len(self.msg_content) > 300 else "")
                    quote = "\n".join(f"> {line}" for line in truncated.split("\n"))
                    reason = f"{reason}\n\n{quote}"
                durations = {"1m": 60, "5m": 300, "10m": 600, "1h": 3600, "1d": 86400, "1w": 604800}
                view = View()
                sel = Select(options=[discord.SelectOption(label=k) for k in durations])
                async def cb(i):
                    sec = durations[sel.values[0]]
                    try:
                        await self.target_user.timeout(timedelta(seconds=sec), reason=reason[:512])
                        await i.response.send_message(f"Timed out: {sel.values[0]}", ephemeral=True)

                        view_rep = LayoutView.from_message(self.report_msg)
                        self.report_cog._log_action_to_view(view_rep, f"Timed out by {i.user.mention}")
                        await self.report_msg.edit(view=view_rep)

                    except Exception as e:
                        await i.response.send_message(str(e), ephemeral=True)
                sel.callback = cb
                view.add_item(sel)
                await inter.response.send_message("Select Duration", view=view, ephemeral=True)

        if not self._check_perms(interaction): return await interaction.response.send_message("No permission.", ephemeral=True)

        msg_content = None
        if channel_id and message_id:
            try:
                ch = interaction.guild.get_channel(channel_id)
                if ch:
                    fetched = await ch.fetch_message(message_id)
                    msg_content = fetched.content or None
            except Exception:
                pass

        try:
            user = interaction.guild.get_member(user_id)
            if user:
                mod_cog = self.client.get_cog("ModerationLogsCog")
                await interaction.response.send_modal(TimeoutReasonModal(user, mod_cog, interaction.message, self, msg_content))
            else:
                await interaction.response.send_message("User 404.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

    async def handle_delete(self, interaction, channel_id, message_id):
        if not self._check_perms_msg(interaction): return await interaction.response.send_message("No permission.", ephemeral=True)
        try:
             channel = interaction.guild.get_channel(channel_id)
             if channel:
                 try:
                     msg = await channel.fetch_message(message_id)
                     await msg.delete()
                 except: pass # Message might already be deleted
                 
                 # Disable button
                 view = LayoutView.from_message(interaction.message)
                 
                 # Walk items to find the button
                 # LayoutView should support walking children or finding by custom_id?
                 # Since we used ActionRows in Container, we might need to search deeper.
                 # But standard discord.py flattening might work if LayoutView behaves like View.
                 # Let's assume standard iteration works or try to find by ID if possible.
                 for item in view.children:
                     if isinstance(item, Button) and item.custom_id == f"rep:del:{channel_id}:{message_id}":
                         item.disabled = True
                         break
                     # V2 Support: Check for Container/ActionRow wrapping? 
                     # If from_message flattens, great. If not, we might need to dig.
                     # Given the error was "Container cannot be added to View", LayoutView.from_message MUST handle containers.
                     # It likely returns a LayoutView with a Container child.
                 
                 # If we didn't find top-level button (likely inside container), we search recursively
                 def disable_nested(items):
                     for i in items:
                         if isinstance(i, Button) and i.custom_id == f"rep:del:{channel_id}:{message_id}":
                             i.disabled = True
                             return True
                         if hasattr(i, 'children'): # Container or ActionRow
                             if disable_nested(i.children): return True
                     return False
                 
                 disable_nested(view.children)

                 self._log_action_to_view(view, f"Deleted message by {interaction.user.mention}")
                 
                 await interaction.response.edit_message(view=view)
                 await interaction.followup.send("Deleted.", ephemeral=True)
             else:
                 await interaction.response.send_message("Channel not found.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

    async def handle_dismiss(self, interaction):
        if not self._check_perms(interaction): return await interaction.response.send_message("No permission.", ephemeral=True)
        try:
            # Disable all buttons
            view = LayoutView.from_message(interaction.message)
            
            def disable_all(items):
                for i in items:
                    if hasattr(i, 'disabled'):
                        i.disabled = True
                    if hasattr(i, 'children'):
                        disable_all(i.children)
            
            disable_all(view.children)

            self._log_action_to_view(view, f"Dismissed by {interaction.user.mention}")
            
            await interaction.response.edit_message(view=view)

        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

    async def handle_context(self, interaction, channel_id, message_id):
        if not self._check_perms(interaction): return
        await interaction.response.defer(ephemeral=True)
        try:
             ch = interaction.guild.get_channel(channel_id)
             if ch:
                 # Use Object(id=...) to fetch history around a message even if it's deleted
                 # fetch_message(id) would 404 if deleted
                 pivot = discord.Object(id=message_id)
                 hist = [m async for m in ch.history(around=pivot, limit=11)]
                 hist.sort(key=lambda m: m.created_at)
                 txt = "\n".join([f"[{m.created_at.strftime('%H:%M')}] {m.author}: {m.clean_content}" for m in hist])
                 if len(txt) > 2000:
                     f = io.StringIO(txt)
                     await interaction.followup.send(file=discord.File(f, "ctx.txt"), ephemeral=True)
                 else:
                     await interaction.followup.send(f"Context:\n```{txt}```", ephemeral=True)
             else:
                 await interaction.followup.send("Channel not found.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Err: {e}", ephemeral=True)

    async def report(self, interaction: discord.Interaction, message: discord.Message):
        moderation_cog = self.client.get_cog("ModerationLogsCog")
        if not moderation_cog:
            await interaction.response.send_message("Moderation cog is not loaded.", ephemeral=True)
            return

        if message.author.bot:
            await interaction.response.send_message("You cannot report a bot's message.", ephemeral=True)
            return

        STAFF_ROLE_ID = config.get_role_id("mod")
        staff_role = interaction.guild.get_role(STAFF_ROLE_ID)
        
        if staff_role and message.author.top_role.position >= staff_role.position:
             embed = discord.Embed(title = "You cannot report a staff member, if there's a problem with the behavior of one our staff please create an \"Appeal\" ticket in <#1274120811434737726>", color = 0x62fc03)
             await interaction.response.send_message(embed=embed, ephemeral=True)
             return

        view = ReportCreationLayout(interaction.user, message, moderation_cog, self.client)
        await interaction.response.send_message(view=view, ephemeral=True)

async def setup(bot):
    await bot.add_cog(ReportMessage(bot))
