import discord
from discord import app_commands, Interaction, PermissionOverwrite, Forbidden, HTTPException, Embed
from discord.ext import commands
from helpers import is_sstaff

EXCLUDED_CATEGORY_IDS = [982571843909201970, 1159130467774238750]
MODERATOR_ROLE_IDS = [982992302651899934, 1270097330934386791, 1309609540299522048, 1127585799433633862, 1309609594397655090]
LOG_CHANNEL_ID = 1092377807532863539  # Replace with your designated log channel ID

# Dictionary to store original permissions during lockdown
original_permissions = {}

class LockdownCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction: Interaction, error):
        # In discord.py, app command errors are handled in tree.on_error or per-command error handlers
        # This listener might catch cog-local errors if registered properly, but typical hybrid usage varies.
        # discord.py specific error handling for app commands:
        if isinstance(error, app_commands.MissingPermissions):
            msg = "❌ You do not have the required permissions to use this command."
        elif isinstance(error, app_commands.BotMissingPermissions):
             msg = "❌ I do not have the necessary permissions to perform this action."
        elif isinstance(error, Forbidden):
            msg = "❌ I do not have the necessary permissions to perform this action."
        else:
            # Avoid spamming user for generic errors unless necessary
            # print(f"An error occurred: {error}")
            return

        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except Exception:
            pass

    server_group = app_commands.Group(name="server", description="Manage server lockdown: lock, unlock, and adjust visibility.")

    @server_group.command(name="lock", description="Lock down the server.")
    @app_commands.describe(hide="Whether to hide channels during lockdown")
    @app_commands.check(is_sstaff)
    async def on(self, interaction: Interaction, hide: bool = False):
        guild = interaction.guild
        log_channel = guild.get_channel(LOG_CHANNEL_ID)

        if not log_channel:
            await interaction.response.send_message(
                "❌ Log channel could not be found.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        log_messages = {"channels": [], "threads": [], "skipped": []}

        try:
            # Lock all channels except those under excluded categories
            for channel in guild.channels:
                if channel.category and channel.category.id in EXCLUDED_CATEGORY_IDS:
                    log_messages["skipped"].append(f"🔸 {channel.mention} (Excluded Category)")
                    continue

                original_permissions[channel.id] = channel.overwrites.copy()  # Save original overwrites

                locked_roles = []
                for role, overwrite in channel.overwrites.items():
                    if role.id in MODERATOR_ROLE_IDS or not isinstance(role, discord.Role):
                        continue

                    # Apply lockdown restrictions
                    if isinstance(channel, (discord.TextChannel, discord.ForumChannel)):
                        overwrite.send_messages = False
                        if hide:
                            overwrite.view_channel = False
                    elif isinstance(channel, discord.VoiceChannel):
                        overwrite.connect = False
                        if hide:
                            overwrite.view_channel = False
                    elif isinstance(channel, discord.StageChannel):
                        overwrite.request_to_speak = False
                        if hide:
                            overwrite.view_channel = False
                    else:
                        continue

                    await channel.set_permissions(role, overwrite=overwrite, reason="Server lockdown initiated.")
                    locked_roles.append(role.mention)

                if locked_roles:
                    log_messages["channels"].append(f"🔒 {channel.mention} - Roles Locked: {', '.join(locked_roles)}" + (" (Hidden)" if hide else ""))

            # Lock all active threads under included categories
            for thread in guild.threads:
                if thread.parent and thread.parent.category and thread.parent.category.id in EXCLUDED_CATEGORY_IDS:
                    log_messages["skipped"].append(f"🔸 {thread.mention} (Parent in Excluded Category)")
                    continue

                await thread.edit(locked=True)
                log_messages["threads"].append(f"🔒 {thread.mention} (Thread Locked)")

            await interaction.followup.send("🔒 Server is now in lockdown.", ephemeral=True)

        except Forbidden:
            await interaction.followup.send("❌ I lack the necessary permissions.", ephemeral=True)
        except HTTPException as e:
            await interaction.followup.send(f"❌ HTTP error occurred: {e}", ephemeral=True)
        except Exception as e:
            await interaction.followup.send("❌ An unexpected error occurred.", ephemeral=True)
            log_messages.setdefault("errors", []).append(f"⚠️ An error occurred: `{e}`")
            print(f"An error occurred during lockdown: {e}")

        # Send log embed
        await self.send_log_embed(log_channel, "Lockdown Log", log_messages)

    @server_group.command(name="unlock", description="Lift the server lockdown.")
    @app_commands.check(is_sstaff)
    async def unlock(self, interaction: Interaction):
        guild = interaction.guild
        log_channel = guild.get_channel(LOG_CHANNEL_ID)

        if not log_channel:
            await interaction.response.send_message(
                "❌ Log channel could not be found.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        log_messages = {"channels": [], "threads": [], "skipped": []}

        try:
            # Restore original permissions for all channels
            for channel in guild.channels:
                if channel.id in original_permissions:
                    # In dpy, set_permissions maps target -> overwrite
                    # To restore, we iterate over our saved overwrites
                    # WARNING: set_permissions replaces overwrites for that target.
                    # It doesn't reset *other* formatting changes if manual edits occurred in between.
                    # But for restoration this is usually what we want.
                    for role, overwrite in original_permissions[channel.id].items():
                         await channel.set_permissions(role, overwrite=overwrite, reason="Server lockdown lifted.")
                    
                    log_messages["channels"].append(f"🔓 {channel.mention} (Permissions Restored)")

            # Unlock all active threads under included categories
            for thread in guild.threads:
                if thread.parent and thread.parent.category and thread.parent.category.id in EXCLUDED_CATEGORY_IDS:
                    log_messages["skipped"].append(f"🔸 {thread.mention} (Parent in Excluded Category)")
                    continue

                await thread.edit(locked=False)
                log_messages["threads"].append(f"🔓 {thread.mention} (Thread Unlocked)")

            await interaction.followup.send("🔓 Server lockdown has been lifted.", ephemeral=True)

        except Forbidden:
            await interaction.followup.send("❌ I lack the necessary permissions.", ephemeral=True)
        except HTTPException as e:
            await interaction.followup.send(f"❌ HTTP error occurred: {e}", ephemeral=True)
        except Exception as e:
            await interaction.followup.send("❌ An unexpected error occurred.", ephemeral=True)
            log_messages.setdefault("errors", []).append(f"⚠️ An error occurred: `{e}`")
            print(f"An error occurred during unlock: {e}")

        # Send log embed
        await self.send_log_embed(log_channel, "Unlock Log", log_messages)

    async def send_log_embed(self, log_channel, title, log_messages):
        embed = Embed(title=title, color=discord.Color.blue())

        for key, messages in log_messages.items():
            if not messages:
                continue

            chunks = [messages[i:i + 5] for i in range(0, len(messages), 5)]  # 5 lines per field to avoid overflow
            for i, chunk in enumerate(chunks):
                embed.add_field(name=f"{key.capitalize()} (Part {i + 1})", value="\n".join(chunk), inline=False)

        await log_channel.send(embed=embed)

async def setup(bot):
    await bot.add_cog(LockdownCog(bot))
