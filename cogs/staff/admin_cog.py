import asyncio
import os
import sys
import discord
from discord import app_commands, Interaction, ButtonStyle
from discord.ext import commands
from discord.ui import View, Button

# Import local helpers and config
from helpers import is_staff, can_dm, Colors
from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

# Default ID for the "Get Role" button (fallback if not in config)
DEFAULT_ROLE_ID = config.get("auto_role_id", 1459205745785704550) 
LOG_CHANNEL_ID = config.get("log_channel_id", 1184998625055604866)

# ────────────────────────────────────────────────────────────────────────────────
# Views
# ────────────────────────────────────────────────────────────────────────────────

class RoleButtonView(View):
    """
    A persistent view that allows users to self-assign a specific role.
    """
    def __init__(self, role_id: int = DEFAULT_ROLE_ID):
        super().__init__(timeout=None)
        self.role_id = role_id

    @discord.ui.button(label="Get Role", style=ButtonStyle.primary, emoji="🛡️", custom_id="persistent_role_button")
    async def assign_role(self, interaction: Interaction, button: Button):
        guild = interaction.guild
        if not guild:
            return await interaction.response.send_message("This button only works in a server.", ephemeral=True)

        # Fetch role dynamically to ensure it still exists
        role = guild.get_role(self.role_id)
        if not role:
            return await interaction.response.send_message(f"⚠️ Error: Role with ID `{self.role_id}` not found. Please contact staff.", ephemeral=True)

        user = interaction.user
        
        # Toggle Logic (Optional: currently just adds, but you could make it toggle)
        if role in user.roles:
            await interaction.response.send_message(f"You already have the **{role.name}** role!", ephemeral=True)
        else:
            try:
                await user.add_roles(role)
                await interaction.response.send_message(f"<:success:1364819193203261450> Successfully assigned the **{role.name}** role!", ephemeral=True)
            except discord.Forbidden:
                await interaction.response.send_message("🚫 I do not have permission to assign this role. Check my hierarchy.", ephemeral=True)
            except Exception as e:
                await interaction.response.send_message(f"❌ Something went wrong: {e}", ephemeral=True)


class ConfirmRestartView(View):
    def __init__(self, cog: "AdminCog", requester_id: int):
        super().__init__(timeout=30)
        self.cog = cog
        self.requester_id = requester_id

    async def interaction_check(self, interaction: Interaction) -> bool:
        """Centralized check for all buttons in this view."""
        is_owner = await interaction.client.is_owner(interaction.user)
        if interaction.user.id != self.requester_id and not is_owner:
            await interaction.response.send_message("You cannot interact with this menu.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Restart Now", style=ButtonStyle.danger)
    async def confirm(self, interaction: Interaction, button: Button):
        # Disable buttons
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(content="🔄 Restarting system...", view=self)
        
        # Trigger restart in the cog
        asyncio.create_task(self.cog._restart())

    @discord.ui.button(label="Cancel", style=ButtonStyle.secondary)
    async def cancel(self, interaction: Interaction, button: Button):
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(content="🛑 Restart cancelled.", view=self)

# ────────────────────────────────────────────────────────────────────────────────
# Admin Cog
# ────────────────────────────────────────────────────────────────────────────────

class AdminCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._restarting = False

    # ------------------------------------------------------------------
    # Staff Tools
    # ------------------------------------------------------------------

    @app_commands.command(name="dm", description="Privately send a DM to a user via the bot.")
    @app_commands.check(is_staff)
    @app_commands.describe(user="The user to DM", msg="The message content")
    async def dm(self, interaction: Interaction, user: discord.User, msg: str):
        """Send a DM to a user and log it."""
        if await can_dm(interaction):
            log_channel = self.bot.get_channel(LOG_CHANNEL_ID)
            
            try:
                # Construct Embed
                embed = discord.Embed(description=msg, color=discord.Color.random())
                embed.set_author(name="Message from Server Staff")
                
                footer_text = f"Sent from {interaction.guild.name}" if interaction.guild else "Sent from Server"
                icon_url = interaction.guild.icon.url if interaction.guild and interaction.guild.icon else None
                embed.set_footer(text=footer_text, icon_url=icon_url)

                # Send
                await user.send(embed=embed, content="**You have received a message:**")
                await interaction.response.send_message(f"✅ DM sent to {user.mention}.", ephemeral=True)

                # Log
                if log_channel:
                    log_embed = discord.Embed(
                        title="Outgoing DM Log",
                        description=f"**Staff:** {interaction.user.mention}\n**Recipient:** {user.mention}\n\n**Content:**\n{msg}",
                        color=discord.Color.blue()
                    )
                    await log_channel.send(embed=log_embed)

            except discord.Forbidden:
                err = f"❌ Could not DM {user.mention}. They may have DMs off."
                if not interaction.response.is_done():
                    await interaction.response.send_message(err, ephemeral=True)
                else:
                    await interaction.followup.send(err, ephemeral=True)
                    
                if log_channel:
                    await log_channel.send(f"⚠️ **Failed DM Attempt**\nFrom: {interaction.user.mention}\nTo: {user.mention}\nReason: DMs closed.")
            
            except Exception as e:
                if not interaction.response.is_done():
                    await interaction.response.send_message(f"❌ An error occurred: {e}", ephemeral=True)
                else:
                    await interaction.followup.send(f"❌ An error occurred: {e}", ephemeral=True)

    # ------------------------------------------------------------------
    # System Management (Owner Only)
    # ------------------------------------------------------------------

    system_group = app_commands.Group(name="system", description="System maintenance commands")

    @system_group.command(name="reload", description="Hot-reload a cog.")
    @app_commands.describe(cog="The Cog to reload")
    async def reload_cog(self, interaction: Interaction, cog: str):
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message("Only the owner can use this.", ephemeral=True)
            return

        try:
            await self.bot.reload_extension(cog)
            print(f"{Colors.green('RELOAD')} :: {cog} reloaded by {interaction.user}")
            await interaction.response.send_message(f"<:success:1364819193203261450> Reloaded `{cog}` successfully.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Error reloading `{cog}`:\n```py\n{e}\n```", ephemeral=True)

    @reload_cog.autocomplete("cog")
    async def reload_cog_autocomplete(self, interaction: Interaction, current: str):
        # Exclude admin_cog from reload list to prevent self-termination issues during dev
        available_cogs = [c for c in self.bot.extensions.keys() if 'admin_cog' not in c]
        
        if current:
            filtered = [c for c in available_cogs if current.lower() in c.lower()]
        else:
            filtered = available_cogs
            
        return [app_commands.Choice(name=c, value=c) for c in filtered[:25]]

    @system_group.command(name="fix_games", description="Fix stuck Nightmare games (Practice/Corrupt states).")
    async def fix_nightmare_games(self, interaction: Interaction):
        if not await self.bot.is_owner(interaction.user):
             return await interaction.response.send_message("Only the owner can use this.", ephemeral=True)
             
        import aiosqlite, json
        await interaction.response.defer(ephemeral=True)
        count = 0
        db_path = "data/maki.db" # Hardcoded relevant path
        
        async with aiosqlite.connect(db_path) as db:
            # 1. Fetch all active
            async with db.execute("SELECT user_id, state_data FROM nightmare_games WHERE finished = 0") as cursor:
                rows = await cursor.fetchall()
            
            to_delete = []
            for uid, state_str in rows:
                try:
                    state = json.loads(state_str)
                    # Delete if Practice OR if mode key is missing (Legacy Corruption)
                    if state.get("mode") == "Practice" or "mode" not in state:
                        to_delete.append(uid)
                except:
                     # If JSON is corrupt, also delete
                     to_delete.append(uid)
            
            for uid in to_delete:
                await db.execute("DELETE FROM nightmare_games WHERE user_id = ?", (uid,))
                count += 1
            
            await db.commit()
            
        await interaction.followup.send(f"✅ Cleaned **{count}** stuck/practice sessions.", ephemeral=True)

    @system_group.command(name="restart", description="Restart the bot process.")
    async def restart_cmd(self, interaction: Interaction):
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message("Only the owner can use this.", ephemeral=True)
            return

        if self._restarting:
            return await interaction.response.send_message("⚠️ A restart is already in progress.", ephemeral=True)
        
        view = ConfirmRestartView(self, interaction.user.id)
        await interaction.response.send_message("⚠️ **System Restart**\nAre you sure you want to restart the bot process?", view=view, ephemeral=True)

    async def _restart(self):
        """Internal restart logic."""
        if self._restarting: return
        self._restarting = True

        # Set status to offline/invisible
        try:
            await self.bot.change_presence(status=discord.Status.invisible)
        except Exception:
            pass

        await asyncio.sleep(0.5)

        # Execute restart
        python = sys.executable
        os.execv(python, [python] + sys.argv)

    # ------------------------------------------------------------------
    # Role Management
    # ------------------------------------------------------------------

    role_group = app_commands.Group(name="role", description="Role management tools")

    @role_group.command(name="button", description="Spawn a 'Get Role' button.")
    @app_commands.describe(role="The role to assign", channel="Channel to send button to", message_text="Message content")
    async def spawn_role_button(
        self, 
        interaction: Interaction, 
        role: discord.Role = None,
        channel: discord.TextChannel = None,
        message_text: str = "Click the button below to get the role!"
    ):
        if not await self.bot.is_owner(interaction.user):
            return await interaction.response.send_message("Only the owner can use this command.", ephemeral=True)
        
        target_channel = channel or interaction.channel
        target_role_id = role.id if role else DEFAULT_ROLE_ID

        # Permission Check
        if not target_channel.permissions_for(interaction.guild.me).send_messages:
            return await interaction.response.send_message(f"🚫 I cannot send messages in {target_channel.mention}.", ephemeral=True)

        try:
            # Instantiate view with specific ID
            view = RoleButtonView(role_id=target_role_id)
            await target_channel.send(content=message_text, view=view)
            await interaction.response.send_message(f"✅ Role button for <@&{target_role_id}> sent to {target_channel.mention}", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to send button: {e}", ephemeral=True)

    # ------------------------------------------------------------------
    # Sudo Panel (Owner Special)
    # ------------------------------------------------------------------

    SUDO_USER_ID = 339513008835395587
    
    # Store active sudo sessions: {admin_id: target_member}
    _sudo_sessions: dict = {}

    @app_commands.command(name="sudo", description="Impersonate a user and run commands as them.")
    @app_commands.describe(user="User to impersonate (leave empty to open panel)")
    async def sudo_panel(self, interaction: Interaction, user: discord.Member = None):
        if interaction.user.id != self.SUDO_USER_ID and not await self.bot.is_owner(interaction.user):
            return await interaction.response.send_message("🚫 Access Denied.", ephemeral=True)
        
        if user:
            # Quick set target
            AdminCog._sudo_sessions[interaction.user.id] = user
            view = SudoLayout(self, interaction.user.id)
            view.target_user = user
            view.update_content()
            await interaction.response.send_message(
                view=view, 
                ephemeral=True
            )
        else:
            view = SudoLayout(self, interaction.user.id)
            await interaction.response.send_message(view=view, ephemeral=True)

    @app_commands.command(name="unsudo", description="End your sudo session.")
    async def unsudo(self, interaction: Interaction):
        if interaction.user.id in AdminCog._sudo_sessions:
            del AdminCog._sudo_sessions[interaction.user.id]
            await interaction.response.send_message("<:success:1364819193203261450> Sudo session ended.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ No active sudo session.", ephemeral=True)

    async def _invoke_command_proxy(self, interaction: Interaction, target_user: discord.Member, command: app_commands.Command, raw_values: dict):
        """Invoke command with converted parameters (Shared Logic)."""
        final_kwargs = {}
        
        # Build param map for conversion
        params_map = {p.name: p for p in command.parameters}

        for name, value in raw_values.items():
            param = params_map.get(name)
            if not param:
                continue
            
            converted = await self._convert_param(interaction, param, value)
            if converted is not None:
                final_kwargs[name] = converted

        # Create Proxy Context
        proxy = ProxyInteraction(interaction, target_user)
        
        try:
            if command.binding:
                await command._callback(command.binding, proxy, **final_kwargs)
            else:
                await command._callback(proxy, **final_kwargs)
                
            await interaction.followup.send(f"▶️ Command logic invoked.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Callback invocation failed: {e}", ephemeral=True)

    async def _convert_param(self, interaction: Interaction, param, value: str):
        """Convert string input to expected type."""
        value = str(value).strip()
        ptype = param.type
        
        # String
        if ptype == discord.AppCommandOptionType.string:
            return value
            
        # Integer
        elif ptype == discord.AppCommandOptionType.integer:
            try:
                return int(value)
            except ValueError:
                raise ValueError(f"Parameter '{param.name}' expects an integer, got '{value}'")
                
        # Number
        elif ptype == discord.AppCommandOptionType.number:
            try:
                return float(value)
            except ValueError:
                raise ValueError(f"Parameter '{param.name}' expects a number, got '{value}'")
                
        # Boolean
        elif ptype == discord.AppCommandOptionType.boolean:
            return value.lower() in ("true", "yes", "1", "on")
            
        # User / Member
        elif ptype == discord.AppCommandOptionType.user:
            try:
                user_id_str = value.strip("<@!>")
                if not user_id_str.isdigit():
                     raise ValueError(f"Invalid User ID format: {value}")
                
                user_id = int(user_id_str)
                member = interaction.guild.get_member(user_id)
                if member: return member
                
                user = await self.bot.fetch_user(user_id)
                if user: return user
                
                raise ValueError(f"User not found: {user_id}")
            except Exception as e:
                raise ValueError(f"Failed to find user '{value}': {e}")

        # Channel
        elif ptype == discord.AppCommandOptionType.channel:
             try:
                 chan_id = int(value.strip("<#>"))
                 channel = interaction.guild.get_channel(chan_id) or await self.bot.fetch_channel(chan_id)
                 if not channel: raise ValueError("Channel not found")
                 return channel
             except:
                 raise ValueError(f"Invalid Channel ID: {value}")
                 
        # Role
        elif ptype == discord.AppCommandOptionType.role:
             try:
                 role_id = int(value.strip("<@&>"))
                 role = interaction.guild.get_role(role_id)
                 if not role: raise ValueError("Role not found")
                 return role
             except:
                 raise ValueError(f"Invalid Role ID: {value}")
        
        return value


# ────────────────────────────────────────────────────────────────────────────────
# Proxy Interaction (for sudo impersonation)
# ────────────────────────────────────────────────────────────────────────────────

class ProxyResponse:
    """Wrapper that redirects send_message to followup if already responded."""
    def __init__(self, interaction):
        self._interaction = interaction
        
    def __getattr__(self, name):
        return getattr(self._interaction.response, name)
        
    async def send_message(self, *args, **kwargs):
        if self._interaction.response.is_done():
            return await self._interaction.followup.send(*args, **kwargs)
        else:
            return await self._interaction.response.send_message(*args, **kwargs)

    async def defer(self, *args, **kwargs):
        if not self._interaction.response.is_done():
            await self._interaction.response.defer(*args, **kwargs)


class ProxyInteraction:
    """
    A wrapper around discord.Interaction that returns a different user.
    Used for sudo impersonation.
    """
    def __init__(self, real_interaction: Interaction, impersonated_user: discord.Member):
        self._real = real_interaction
        self._impersonated = impersonated_user
    
    @property
    def user(self):
        return self._impersonated
    
    @property
    def response(self):
        return ProxyResponse(self._real)
    
    # Delegate everything else to the real interaction
    def __getattr__(self, name):
        return getattr(self._real, name)


# ────────────────────────────────────────────────────────────────────────────────
# Sudo Layout (Components V2)
# ────────────────────────────────────────────────────────────────────────────────

from discord.ui import LayoutView, Container, TextDisplay, ActionRow, Modal, TextInput, Select
from discord import app_commands

class SudoLayout(LayoutView):
    def __init__(self, cog, admin_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.bot = cog.bot
        self.admin_id = admin_id
        self.target_user = AdminCog._sudo_sessions.get(admin_id)
        self.selected_command = None
        self.search_query = ""
        self.update_content()

    def get_all_commands(self, ignore_limit=False):
        """Get all commands from the bot's command tree."""
        commands = []
        for cmd in self.bot.tree.walk_commands():
            if isinstance(cmd, app_commands.Command):
                # Apply Search
                if self.search_query:
                    if self.search_query.lower() in cmd.qualified_name.lower():
                        commands.append(cmd)
                else:
                    commands.append(cmd)
        
        res = sorted(commands, key=lambda c: c.qualified_name)
        return res if ignore_limit else res[:25]

    def update_content(self):
        self.clear_items()
        container = Container(accent_color=discord.Color.dark_red())
        
        container.add_item(TextDisplay("# 🔒 Sudo Panel\n*Run ANY command as another user*"))
        
        if self.target_user:
            container.add_item(TextDisplay(f"**Impersonating:** {self.target_user.mention} (`{self.target_user.id}`)"))
        else:
            container.add_item(TextDisplay("**Target:** *Not Set* — Select a user to impersonate."))

        # Row 1: User Selection
        row1 = ActionRow()
        select_btn = Button(label="Select User", style=ButtonStyle.primary, emoji="👤")
        select_btn.callback = self.select_user_cb
        row1.add_item(select_btn)
        
        if self.target_user:
            clear_btn = Button(label="Clear Target", style=ButtonStyle.secondary, emoji="🗑️")
            clear_btn.callback = self.clear_target_cb
            row1.add_item(clear_btn)
        
        bot_echo_btn = Button(label="Echo (Bot)", style=ButtonStyle.secondary, emoji="🤖")
        bot_echo_btn.callback = self.speak_as_bot_cb
        row1.add_item(bot_echo_btn)
        
        container.add_item(row1)

        # Row 2: Command Search & Dropdown (only if target set)
        if self.target_user:
            # Search / Filter Button Row
            search_row = ActionRow()
            search_btn = Button(label="Search/Filter Commands", style=ButtonStyle.secondary, emoji="🔍")
            search_btn.callback = self.search_cmd_cb
            search_row.add_item(search_btn)
            
            if self.search_query:
                clear_search = Button(label="Clear Filter", style=ButtonStyle.danger, emoji="✖️")
                # Inline callback for simplicity or define method
                async def clr_cb(intx):
                    self.search_query = ""
                    self.update_content()
                    await intx.response.edit_message(view=self)
                clear_search.callback = clr_cb
                search_row.add_item(clear_search)
                
            container.add_item(search_row)

            # Dropdown
            commands = self.get_all_commands()
            if commands:
                options = [
                    discord.SelectOption(
                        label=f"/{cmd.qualified_name}"[:100],
                        value=cmd.qualified_name,
                        description=cmd.description[:50] if cmd.description else "No description"
                    ) for cmd in commands
                ]
                
                cmd_select = Select(
                    placeholder=f"Select a command... ({len(commands)} shown)" + (f" [Filter: {self.search_query}]" if self.search_query else ""),
                    options=options,
                    min_values=1,
                    max_values=1
                )
                cmd_select.callback = self.command_selected_cb
                container.add_item(ActionRow(cmd_select))
            else:
                 container.add_item(TextDisplay(f"*No commands found matching '{self.search_query}'*"))
            
            # Helper text
            container.add_item(TextDisplay("*Select a command above. If you don't see it, use Search.*"))


        # Row 3: Speak Actions (only if target set)
        if self.target_user:
            row3 = ActionRow()
            
            speak_btn = Button(label="Echo (User)", style=ButtonStyle.secondary, emoji="🗣️")
            speak_btn.callback = self.speak_as_cb
            row3.add_item(speak_btn)
            
            data_btn = Button(label="Manage Data", style=ButtonStyle.danger, emoji="🛠️")
            data_btn.callback = self.manage_data_cb
            row3.add_item(data_btn)
            
            container.add_item(row3)

        self.add_item(container)

    async def select_user_cb(self, interaction: Interaction):
        modal = UserSelectModal(self)
        await interaction.response.send_modal(modal)

    async def search_cmd_cb(self, interaction: Interaction):
        modal = SudoSearchModal(self)
        await interaction.response.send_modal(modal)

    async def clear_target_cb(self, interaction: Interaction):
        if self.admin_id in AdminCog._sudo_sessions:
            del AdminCog._sudo_sessions[self.admin_id]
        self.target_user = None
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def command_selected_cb(self, interaction: Interaction):
        if not self.target_user:
            return await interaction.response.send_message("No target set.", ephemeral=True)
        
        cmd_name = interaction.data["values"][0]
        
        # Find the command
        command = None
        for cmd in self.get_all_commands(ignore_limit=True):
             if cmd.qualified_name == cmd_name:
                 command = cmd
                 break

        
        if not command:
            return await interaction.response.send_message(f"Command `{cmd_name}` not found.", ephemeral=True)
        
        
        # Check if command has parameters
        # If no parameters, we skip the modal and invoke directly
        has_params = len(list(command.parameters)) > 0

        if not has_params:
            # Direct Invoke
            await interaction.response.send_message(
                f"<:success:1364819193203261450> **Sudo Command Initiated**\n"
                f"**Command:** `/{command.qualified_name}`\n"
                f"**Ran as:** {self.target_user.mention}\n"
                f"**Parameters:** None",
                ephemeral=True
            )
            try:
                await self.cog._invoke_command_proxy(interaction, self.target_user, command, {})
            except Exception as e:
                await interaction.followup.send(f"⚠️ Execution error: {e}", ephemeral=True)
        else:
            # Show modal for command parameters
            modal = SudoCommandModal(self.cog, self.target_user, command)
            await interaction.response.send_modal(modal)

    async def speak_as_cb(self, interaction: Interaction):
        if not self.target_user:
            return await interaction.response.send_message("No target set.", ephemeral=True)
        modal = SudoSpeakModal(self.bot, self.target_user)
        await interaction.response.send_modal(modal)

    async def speak_as_bot_cb(self, interaction: Interaction):
        modal = SudoBotEchoModal(self.bot)
        await interaction.response.send_modal(modal)

    async def manage_data_cb(self, interaction: Interaction):
        if not self.target_user:
             return await interaction.response.send_message("No target set.", ephemeral=True)
        
        view = SudoDataView(self.cog, self.admin_id, self.target_user)
        await interaction.response.edit_message(view=view)


class UserSelectModal(Modal):
    def __init__(self, layout: 'SudoLayout'):
        super().__init__(title="Select User to Impersonate", timeout=None)
        self.layout = layout

        self.user_id_input = TextInput(
            label="User ID",
            placeholder="Enter the User ID to impersonate...",
            style=discord.TextStyle.short,
            min_length=17,
            max_length=20,
            required=True
        )
        self.add_item(self.user_id_input)

    async def on_submit(self, interaction: Interaction):
        try:
            user_id = int(self.user_id_input.value)
            member = interaction.guild.get_member(user_id)
            if not member:
                try:
                    member = await interaction.client.fetch_user(user_id)
                except:
                    return await interaction.response.send_message("User not found.", ephemeral=True)
            
            AdminCog._sudo_sessions[self.layout.admin_id] = member
            self.layout.target_user = member
            self.layout.update_content()
            await interaction.response.edit_message(view=self.layout)
        except ValueError:
            await interaction.response.send_message("Invalid User ID.", ephemeral=True)


class SudoSearchModal(Modal):
    def __init__(self, layout: 'SudoLayout'):
        super().__init__(title="Search Commands", timeout=None)
        self.layout = layout

        self.query_input = TextInput(
            label="Search Query",
            placeholder="e.g. 'gamble', 'ban', 'ticket'...",
            style=discord.TextStyle.short,
            min_length=1,
            max_length=50,
            required=True
        )
        self.add_item(self.query_input)

    async def on_submit(self, interaction: Interaction):
        self.layout.search_query = self.query_input.value
        self.layout.update_content()
        await interaction.response.edit_message(view=self.layout)



class SudoBotEchoModal(Modal):
    """Sends a message AS THE BOT (not webhook)."""
    def __init__(self, bot):
        super().__init__(title="Echo (Bot)", timeout=None)
        self.bot = bot

        self.message_input = TextInput(
            label="Message Content",
            placeholder="Enter message to send as Bot...",
            style=discord.TextStyle.paragraph,
            min_length=1,
            max_length=2000,
            required=True
        )
        self.add_item(self.message_input)

    async def on_submit(self, interaction: Interaction):
        content = self.message_input.value
        await interaction.response.defer(ephemeral=True)
        try:
            await interaction.channel.send(content)
            await interaction.followup.send("✅ Message sent.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Failed to send: {e}", ephemeral=True)


class SudoSpeakModal(Modal):
    """Sends a webhook message as the impersonated user."""
    def __init__(self, bot, impersonated_user):
        super().__init__(title=f"Echo as {impersonated_user.display_name}", timeout=None)
        self.bot = bot
        self.impersonated_user = impersonated_user

        self.message_input = TextInput(
            label="Message Content",
            placeholder="What should they say?",
            style=discord.TextStyle.paragraph,
            min_length=1,
            max_length=2000,
            required=True
        )
        self.add_item(self.message_input)

    async def on_submit(self, interaction: Interaction):
        content = self.message_input.value
        channel = interaction.channel
        
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message("Can only speak in text channels.", ephemeral=True)
        
        await interaction.response.defer(ephemeral=True)
        
        # Get or create webhook
        webhook = None
        webhooks = await channel.webhooks()
        for wh in webhooks:
            if wh.user == self.bot.user:
                webhook = wh
                break
        
        if not webhook:
            try:
                webhook = await channel.create_webhook(name="Sudo Webhook")
            except Exception as e:
                return await interaction.followup.send(f"Failed to create webhook: {e}", ephemeral=True)
        
        # Send message
        try:
            await webhook.send(
                content=content,
                username=self.impersonated_user.display_name,
                avatar_url=self.impersonated_user.display_avatar.url,
                wait=True
            )
            await interaction.followup.send(f"✅ Message sent as {self.impersonated_user.mention}", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed to send message: {e}", ephemeral=True)


class SudoCommandModal(Modal):
    """
    Generic modal that creates inputs for command parameters.
    Invokes the command callback with the impersonated user.
    """
    def __init__(self, cog, impersonated_user, command: app_commands.Command):
        # Truncate title if too long
        title = f"/{command.qualified_name}"[:45]
        super().__init__(title=title, timeout=None)
        self.cog = cog
        self.bot = cog.bot
        self.impersonated_user = impersonated_user
        self.command = command
        self.param_map = {} # Maps param name to text input
        self.params = {} # Maps param name to param object
        
        # Get command parameters (max 5 due to modal limits)
        params_list = list(command.parameters)[:5]
        
        for param in params_list:
            # Determine if required
            required = param.required
            self.params[param.name] = param
            
            # Create text input
            text_input = TextInput(
                label=param.name,
                placeholder=param.description[:100] if param.description else f"Enter {param.name}...",
                style=discord.TextStyle.short if param.type != discord.AppCommandOptionType.string else discord.TextStyle.paragraph,
                required=required,
                max_length=500
            )
            self.param_map[param.name] = text_input
            self.add_item(text_input)
    
    async def on_submit(self, interaction: Interaction):
        # Collect parameter values
        raw_values = {}
        for name, text_input in self.param_map.items():
            value = text_input.value
            if value:
                raw_values[name] = value
        
        # Log simulated action
        param_str = ", ".join(f"{k}={v}" for k, v in raw_values.items())
        await interaction.response.send_message(
            f"<:success:1364819193203261450> **Sudo Command Initiated**\n"
            f"**Command:** `/{self.command.qualified_name}`\n"
            f"**Ran as:** {self.impersonated_user.mention}\n"
            f"**Parameters:** {param_str or 'None'}",
            ephemeral=True
        )
        
        try:
             # Use Cog's invoke
            await self.cog._invoke_command_proxy(interaction, self.impersonated_user, self.command, raw_values)
        except Exception as e:
            await interaction.followup.send(f"⚠️ Execution error: {e}", ephemeral=True)


# ────────────────────────────────────────────────────────────────────────────────
# Data Management Views & Modals
# ────────────────────────────────────────────────────────────────────────────────

class SudoDataView(LayoutView):
    def __init__(self, cog, admin_id: int, target_user: discord.Member):
        super().__init__(timeout=300)
        self.cog = cog
        self.admin_id = admin_id
        self.target_user = target_user
        self.db_path = "data/maki.db"
        self.update_content()
        
    def update_content(self):
        self.clear_items()
        container = Container(accent_color=discord.Color.dark_grey())
        container.add_item(TextDisplay(f"# 🛠️ Data Manager\n**Target:** {self.target_user.mention} (`{self.target_user.id}`)\n*Modifying database directly...*"))
        self.add_item(container)
        
        row = ActionRow()
        
        econ_btn = Button(label="Economy (Credits)", style=ButtonStyle.primary, emoji="💰")
        econ_btn.callback = self.economy_cb
        row.add_item(econ_btn)
        
        level_btn = Button(label="Level & XP", style=ButtonStyle.success, emoji="⭐")
        level_btn.callback = self.level_cb
        row.add_item(level_btn)
        
        nm_btn = Button(label="Nightmare", style=ButtonStyle.primary, emoji="<:weaver_eye:1459400691654066206>")
        nm_btn.callback = self.nightmare_cb
        row.add_item(nm_btn)

        fishing_btn = Button(label="Fishing", style=ButtonStyle.primary, emoji="🎣")
        fishing_btn.callback = self.fishing_cb
        row.add_item(fishing_btn)

        back_btn = Button(label="Back to Panel", style=ButtonStyle.secondary, emoji="↩️")
        back_btn.callback = self.back_cb
        row.add_item(back_btn)

        self.add_item(row)
        
    async def economy_cb(self, interaction: Interaction):
        # Fetch current balance for context
        import aiosqlite
        bal = 0
        async with aiosqlite.connect(self.db_path) as conn:
             async with conn.execute("SELECT balance FROM coins WHERE user_id = ?", (self.target_user.id,)) as c:
                 row = await c.fetchone()
                 if row: bal = row[0]
                 
        modal = SudoEconomyModal(self, bal)
        await interaction.response.send_modal(modal)
        
    async def level_cb(self, interaction: Interaction):
        # Fetch current level/xp/prestige
        import aiosqlite
        xp, level, prestige = 0, 0, 0
        async with aiosqlite.connect(self.db_path) as conn:
             async with conn.execute("SELECT xp, level, prestige FROM xp_data WHERE user_id = ?", (self.target_user.id,)) as c:
                 row = await c.fetchone()
                 if row: 
                     xp, level = row[0], row[1]
                     prestige = row[2] if row[2] else 0
                 
        modal = SudoLevelModal(self, level, xp, prestige)
        await interaction.response.send_modal(modal)

    async def nightmare_cb(self, interaction: Interaction):
        view = SudoNightmareView(self.cog, self.admin_id, self.target_user)
        await view.refresh_data()
        await interaction.response.edit_message(view=view)

    async def fishing_cb(self, interaction: Interaction):
        view = SudoFishingView(self.cog, self.admin_id, self.target_user)
        await view.refresh_data()
        await interaction.response.edit_message(view=view)

    async def back_cb(self, interaction: Interaction):
        from .admin_cog import SudoLayout # Recursive import avoidance if needed, but here we are in same file
        # Actually SudoLayout is in this file, so we can just use it.
        # But we need to pass Cog instance
        view = SudoLayout(self.cog, self.admin_id)
        # SudoLayout init reads global session for target, so it should persist
        await interaction.response.edit_message(view=view)

class SudoEconomyModal(Modal):
    def __init__(self, view: SudoDataView, current_bal: int):
        super().__init__(title="Manage Economy", timeout=None)
        self.view = view
        self.current_bal = current_bal
        
        self.set_input = TextInput(
            label=f"Set Balance (Current: {current_bal})",
            placeholder="Enter absolute amount (or leave empty)",
            required=False,
            style=discord.TextStyle.short
        )
        self.add_input = TextInput(
            label="Add/Remove Amount",
            placeholder="Positive to add, negative to remove",
            required=False,
            style=discord.TextStyle.short
        )
        self.add_item(self.set_input)
        self.add_item(self.add_input)
        
    async def on_submit(self, interaction: Interaction):
        import aiosqlite
        target_id = self.view.target_user.id
        
        set_val = self.set_input.value.strip()
        add_val = self.add_input.value.strip()
        
        await interaction.response.defer(ephemeral=True)
        
        try:
            async with aiosqlite.connect(self.view.db_path) as conn:
                msg = ""
                
                # Priority: Set > Add
                if set_val:
                    new_bal = int(set_val)
                    await conn.execute("INSERT INTO coins (user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = ?", (target_id, new_bal, new_bal))
                    msg += f"Set balance to {new_bal}. "
                
                elif add_val:
                    delta = int(add_val)
                    await conn.execute("INSERT INTO coins (user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?", (target_id, delta, delta))
                    msg += f"Adjusted balance by {delta:+}. "
                
                await conn.commit()
                
            if not msg: msg = "No changes made."
            await interaction.followup.send(f"✅ {msg}", ephemeral=True)
            
        except ValueError:
            await interaction.followup.send("❌ Invalid number format.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Database error: {e}", ephemeral=True)

class SudoLevelModal(Modal):
    def __init__(self, view: SudoDataView, current_lvl: int, current_xp: int, current_prestige: int):
        super().__init__(title="Manage Level & Prestige", timeout=None)
        self.view = view
        
        self.level_input = TextInput(
            label=f"Set Level (Cur: {current_lvl})",
            placeholder="Enter new level...",
            required=False,
            style=discord.TextStyle.short
        )
        self.xp_input = TextInput(
            label=f"Set XP (Cur: {current_xp})",
            placeholder="Enter new total XP...",
            required=False,
            style=discord.TextStyle.short
        )
        self.prestige_input = TextInput(
            label=f"Set Prestige (Cur: {current_prestige})",
            placeholder="Enter new prestige level...",
            required=False,
            style=discord.TextStyle.short
        )
        self.add_item(self.level_input)
        self.add_item(self.xp_input)
        self.add_item(self.prestige_input)
        
    def xp_for_level(self, level: int) -> int:
        return 140 * (level ** 2) - 100 * level
        
    async def on_submit(self, interaction: Interaction):
        import aiosqlite
        import time
        target_id = self.view.target_user.id
        
        lvl_val = self.level_input.value.strip()
        xp_val = self.xp_input.value.strip()
        prest_val = self.prestige_input.value.strip()
        
        await interaction.response.defer(ephemeral=True)
        
        try:
            async with aiosqlite.connect(self.view.db_path) as conn:
                # Fetch current first to allow partial updates
                async with conn.execute("SELECT xp, level, prestige FROM xp_data WHERE user_id = ?", (target_id,)) as c:
                    row = await c.fetchone()
                    curr_xp, curr_lvl = (0, 0)
                    curr_prest = 0
                    if row:
                        curr_xp, curr_lvl = row[0], row[1]
                        curr_prest = row[2] if row[2] else 0
                
                new_lvl = int(lvl_val) if lvl_val else curr_lvl
                new_xp = int(xp_val) if xp_val else curr_xp
                new_prest = int(prest_val) if prest_val else curr_prest
                
                # Align XP/Level if needed
                if lvl_val and not xp_val:
                    new_xp = self.xp_for_level(new_lvl)
                
                if xp_val and not lvl_val:
                    calc_lvl = 0
                    while new_xp >= self.xp_for_level(calc_lvl + 1):
                        calc_lvl += 1
                    new_lvl = calc_lvl
                
                now = time.time()
                await conn.execute("""
                    INSERT INTO xp_data (user_id, xp, level, prestige, last_message_time) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET xp = excluded.xp, level = excluded.level, prestige = excluded.prestige
                """, (target_id, new_xp, new_lvl, new_prest, now))
                await conn.commit()
                
            await interaction.followup.send(f"✅ Updated: P{new_prest} | L{new_lvl} | XP {new_xp}", ephemeral=True)
            
        except ValueError:
            await interaction.followup.send("❌ Invalid input (must be integers).", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Database error: {e}", ephemeral=True)

class SudoNightmareView(LayoutView):
    def __init__(self, cog, admin_id: int, target_user: discord.Member):
        super().__init__(timeout=300)
        self.cog = cog
        self.admin_id = admin_id
        self.target_user = target_user
        self.db_path = "data/maki.db"
        self.last_attempt = None
        self.active_game = False
        self.prestige = 0
        self.legacy_bonus = 0
        
    async def refresh_data(self):
        import aiosqlite
        async with aiosqlite.connect(self.db_path) as db:
            # Stats
            async with db.execute("SELECT prestige, last_nightmare_attempt, legacy_max_level FROM xp_data WHERE user_id = ?", (self.target_user.id,)) as c:
                row = await c.fetchone()
                if row:
                    self.prestige = row[0] or 0
                    self.last_attempt = row[1] # Strong timestamp string
                    self.legacy_bonus = row[2] or 0
            
            # Active Game
            async with db.execute("SELECT 1 FROM nightmare_games WHERE user_id = ? AND finished = 0", (self.target_user.id,)) as c:
                self.active_game = bool(await c.fetchone())
                
        self.update_content()
        
    def update_content(self):
        self.clear_items()
        container = Container(accent_color=discord.Color.purple())
        
        # Header
        container.add_item(TextDisplay(f"# 👁️‍🗨️ Nightmare Management\n**Target:** {self.target_user.mention} (`{self.target_user.id}`)\n"))
        
        # Stats Display
        stats_str = f"**Prestige:** {self.prestige}\n**Legacy Max Lv:** {self.legacy_bonus}\n"
        
        # Active Game Status
        if self.active_game:
            stats_str += "**Active Game:** 🟢 **RUNNING**\n"
        else:
            stats_str += "**Active Game:** ⚪ *None*\n"
            
        # Cooldown Status
        if self.last_attempt:
            import datetime
            try:
                last_dt = datetime.datetime.fromisoformat(self.last_attempt)
                diff = datetime.datetime.now() - last_dt
                if diff.total_seconds() < 43200:
                    hours_left = int((43200 - diff.total_seconds()) // 3600)
                    stats_str += f"**Cooldown:** 🔴 **{hours_left} Hours Remaining**"
                else:
                    stats_str += "**Cooldown:** 🟢 **Ready** (Expired)"
            except:
                stats_str += "**Cooldown:** ⚠️ *Invalid Date Format*"
        else:
            stats_str += "**Cooldown:** 🟢 **Ready** (No history)"
            
        container.add_item(TextDisplay(stats_str))
        self.add_item(container)
        
        # Actions
        row = ActionRow()
        
        # Wipe Cooldown
        cd_btn = Button(label="Reset Cooldown", style=ButtonStyle.primary, emoji="⏳")
        cd_btn.callback = self.reset_cooldown_cb
        row.add_item(cd_btn)
        
        if self.active_game:
             # Reveal
             reveal_btn = Button(label="Reveal Code", style=ButtonStyle.secondary, emoji="🕵️")
             reveal_btn.callback = self.reveal_code_cb
             row.add_item(reveal_btn)
             
             # Wipe Game
             wipe_btn = Button(label="Wipe Active Game", style=ButtonStyle.danger, emoji="🗑️")
             wipe_btn.callback = self.wipe_game_cb
             row.add_item(wipe_btn)
        
        self.add_item(row)
        
        # Nav
        nav_row = ActionRow()
        back_btn = Button(label="Back to Data", style=ButtonStyle.secondary, emoji="↩️")
        back_btn.callback = self.back_cb
        nav_row.add_item(back_btn)
        self.add_item(nav_row)

    async def reset_cooldown_cb(self, interaction: Interaction):
        import aiosqlite
        await interaction.response.defer(ephemeral=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE xp_data SET last_nightmare_attempt = NULL WHERE user_id = ?", (self.target_user.id,))
            await db.commit()
        await interaction.followup.send("✅ Cooldown reset.", ephemeral=True)
        await self.refresh_data()
        await interaction.edit_original_response(view=self)

    async def reveal_code_cb(self, interaction: Interaction):
        import aiosqlite, json
        await interaction.response.defer(ephemeral=True)
        async with aiosqlite.connect(self.db_path) as db:
             async with db.execute("SELECT state_data FROM nightmare_games WHERE user_id = ?", (self.target_user.id,)) as c:
                 row = await c.fetchone()
                 if row:
                      state = json.loads(row[0])
                      secret = " ".join(state.get("secret", []))
                      await interaction.followup.send(f"🕵️ **Secret Code:** `{secret}`", ephemeral=True)
                 else:
                      await interaction.followup.send("❌ No active game found.", ephemeral=True)

    async def wipe_game_cb(self, interaction: Interaction):
        import aiosqlite
        await interaction.response.defer(ephemeral=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM nightmare_games WHERE user_id = ?", (self.target_user.id,))
            await db.commit()
        await interaction.followup.send("✅ Active game wiped.", ephemeral=True)
        await self.refresh_data()
        await interaction.edit_original_response(view=self)
        
    async def back_cb(self, interaction: Interaction):
        view = SudoDataView(self.cog, self.admin_id, self.target_user)
        # Data View doesn't need async refresh on init basically
        await interaction.response.edit_message(view=view)




class SudoFishingView(LayoutView):
    FISHING_DB = "data/fishing.db"

    def __init__(self, cog, admin_id: int, target_user: discord.Member):
        super().__init__(timeout=300)
        self.cog        = cog
        self.admin_id   = admin_id
        self.target_user = target_user
        # profile fields
        self.total_xp   = 0
        self.prestige   = 0
        self.coins      = 0
        self.total_catches = 0
        self.zone_id    = "zone_novice_pond"
        self.last_fished = 0.0

    async def refresh_data(self):
        import aiosqlite
        async with aiosqlite.connect(self.FISHING_DB) as db:
            async with db.execute(
                "SELECT total_xp, prestige, coins, total_catches, zone_id, last_fished "
                "FROM fishing_profile WHERE user_id = ?",
                (str(self.target_user.id),)
            ) as c:
                row = await c.fetchone()
                if row:
                    self.total_xp, self.prestige, self.coins, \
                    self.total_catches, self.zone_id, self.last_fished = row
        self.update_content()

    def update_content(self):
        import time
        self.clear_items()

        # ── header ──
        container = Container(accent_color=discord.Color.blue())
        container.add_item(TextDisplay(
            f"# 🎣 Fishing Data\n"
            f"**Target:** {self.target_user.mention} (`{self.target_user.id}`)"
        ))

        # ── current stats ──
        cd_remaining = max(0.0, self.last_fished - time.time())
        cd_str = f"🔴 {int(cd_remaining)}s remaining" if cd_remaining > 0 else "🟢 Ready"
        container.add_item(TextDisplay(
            f"**Total XP:** {self.total_xp:,}\n"
            f"**Prestige:** {self.prestige}\n"
            f"**Fishing Coins:** {self.coins:,}\n"
            f"**Total Catches:** {self.total_catches:,}\n"
            f"**Current Zone:** `{self.zone_id}`\n"
            f"**Cast Cooldown:** {cd_str}"
        ))
        self.add_item(container)

        # ── actions ──
        row1 = ActionRow()

        edit_btn = Button(label="Edit Stats", style=ButtonStyle.primary, emoji="✏️")
        edit_btn.callback = self.edit_stats_cb
        row1.add_item(edit_btn)

        cd_btn = Button(label="Reset Cooldown", style=ButtonStyle.success, emoji="⏳")
        cd_btn.callback = self.reset_cooldown_cb
        row1.add_item(cd_btn)

        zone_btn = Button(label="Change Zone", style=ButtonStyle.secondary, emoji="🗺️")
        zone_btn.callback = self.change_zone_cb
        row1.add_item(zone_btn)

        wipe_btn = Button(label="Wipe Profile", style=ButtonStyle.danger, emoji="🗑️")
        wipe_btn.callback = self.wipe_profile_cb
        row1.add_item(wipe_btn)

        self.add_item(row1)

        nav = ActionRow()
        back_btn = Button(label="Back to Data", style=ButtonStyle.secondary, emoji="↩️")
        back_btn.callback = self.back_cb
        nav.add_item(back_btn)
        self.add_item(nav)

    async def edit_stats_cb(self, interaction: Interaction):
        modal = SudoFishingStatsModal(self)
        await interaction.response.send_modal(modal)

    async def reset_cooldown_cb(self, interaction: Interaction):
        import aiosqlite
        await interaction.response.defer(ephemeral=True)
        async with aiosqlite.connect(self.FISHING_DB) as db:
            await db.execute(
                "UPDATE fishing_profile SET last_fished = 0 WHERE user_id = ?",
                (str(self.target_user.id),)
            )
            await db.commit()
        await interaction.followup.send("✅ Cast cooldown cleared.", ephemeral=True)
        await self.refresh_data()
        await interaction.edit_original_response(view=self)

    async def change_zone_cb(self, interaction: Interaction):
        modal = SudoFishingZoneModal(self)
        await interaction.response.send_modal(modal)

    async def wipe_profile_cb(self, interaction: Interaction):
        import aiosqlite
        await interaction.response.defer(ephemeral=True)
        uid = str(self.target_user.id)
        async with aiosqlite.connect(self.FISHING_DB) as db:
            for table in (
                "fishing_profile", "fishing_equipment", "fishing_inventory",
                "fishing_codex", "fishing_achievements",
                "fishing_expeditions", "fishing_crew_members", "fishing_daily_quests",
            ):
                await db.execute(f"DELETE FROM {table} WHERE user_id = ?", (uid,))
            await db.commit()
        await interaction.followup.send(
            f"✅ All fishing data wiped for {self.target_user.mention}.", ephemeral=True
        )
        await self.refresh_data()
        await interaction.edit_original_response(view=self)

    async def back_cb(self, interaction: Interaction):
        view = SudoDataView(self.cog, self.admin_id, self.target_user)
        await interaction.response.edit_message(view=view)


class SudoFishingStatsModal(Modal):
    def __init__(self, view: SudoFishingView):
        super().__init__(title="Edit Fishing Stats", timeout=None)
        self.view = view

        self.xp_input = TextInput(
            label=f"Set Total XP (Current: {view.total_xp:,})",
            placeholder="Leave empty to keep current",
            required=False, style=discord.TextStyle.short,
        )
        self.coins_input = TextInput(
            label=f"Set Fishing Coins (Current: {view.coins:,})",
            placeholder="Leave empty to keep current",
            required=False, style=discord.TextStyle.short,
        )
        self.prestige_input = TextInput(
            label=f"Set Prestige (Current: {view.prestige})",
            placeholder="Leave empty to keep current",
            required=False, style=discord.TextStyle.short,
        )
        self.catches_input = TextInput(
            label=f"Set Total Catches (Current: {view.total_catches:,})",
            placeholder="Leave empty to keep current",
            required=False, style=discord.TextStyle.short,
        )
        for item in (self.xp_input, self.coins_input, self.prestige_input, self.catches_input):
            self.add_item(item)

    async def on_submit(self, interaction: Interaction):
        import aiosqlite
        await interaction.response.defer(ephemeral=True)
        uid = str(self.view.target_user.id)

        updates, params = [], []
        try:
            if self.xp_input.value.strip():
                updates.append("total_xp = ?");      params.append(int(self.xp_input.value))
            if self.coins_input.value.strip():
                updates.append("coins = ?");          params.append(int(self.coins_input.value))
            if self.prestige_input.value.strip():
                updates.append("prestige = ?");       params.append(int(self.prestige_input.value))
            if self.catches_input.value.strip():
                updates.append("total_catches = ?");  params.append(int(self.catches_input.value))
        except ValueError:
            return await interaction.followup.send("❌ All values must be integers.", ephemeral=True)

        if not updates:
            return await interaction.followup.send("No changes made.", ephemeral=True)

        params.append(uid)
        async with aiosqlite.connect(self.view.FISHING_DB) as db:
            await db.execute(
                f"INSERT INTO fishing_profile (user_id) VALUES (?) ON CONFLICT(user_id) DO NOTHING",
                (uid,)
            )
            await db.execute(
                f"UPDATE fishing_profile SET {', '.join(updates)} WHERE user_id = ?",
                params,
            )
            await db.commit()

        await interaction.followup.send(f"✅ Updated {len(updates)} field(s).", ephemeral=True)
        await self.view.refresh_data()
        await interaction.edit_original_response(view=self.view)


class SudoFishingZoneModal(Modal):
    def __init__(self, view: SudoFishingView):
        super().__init__(title="Change Fishing Zone", timeout=None)
        self.view = view

        self.zone_input = TextInput(
            label=f"Zone ID (Current: {view.zone_id})",
            placeholder="e.g. zone_void_rift, zone_nameless_deep",
            required=True, style=discord.TextStyle.short,
            max_length=60,
        )
        self.add_item(self.zone_input)

    async def on_submit(self, interaction: Interaction):
        import aiosqlite
        zone = self.zone_input.value.strip()
        await interaction.response.defer(ephemeral=True)
        async with aiosqlite.connect(self.view.FISHING_DB) as db:
            await db.execute(
                "UPDATE fishing_profile SET zone_id = ? WHERE user_id = ?",
                (zone, str(self.view.target_user.id)),
            )
            await db.commit()
        await interaction.followup.send(f"✅ Zone set to `{zone}`.", ephemeral=True)
        await self.view.refresh_data()
        await interaction.edit_original_response(view=self.view)


async def setup(bot):
    await bot.add_cog(AdminCog(bot))