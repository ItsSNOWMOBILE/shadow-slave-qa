import traceback

import discord
from discord import app_commands, Interaction
from discord.ext import commands
from humanfriendly import format_timespan

class SlashErrors(commands.Cog):
    """Slash Error Handling"""
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Register global error handler for the tree
        self.bot.tree.on_error = self.on_tree_error

    async def on_tree_error(self, interaction: Interaction, error: app_commands.AppCommandError):
        # Unwrap nested errors
        error = getattr(error, 'original', error)

        # Stale/expired interaction — happens after bot restarts, nothing to do
        if isinstance(error, discord.NotFound) and error.code == 10062:
            return

        if isinstance(error, app_commands.MissingRole):
            embed = discord.Embed(title="<:warn:1310784890870169651> Access Denied", description="You don't have the required role for this command.", color=discord.Color.dark_red())
            await interaction.response.send_message(embed=embed, ephemeral=True)
        
        elif isinstance(error, app_commands.MissingPermissions):
            embed = discord.Embed(title="<:warn:1310784890870169651> Access Denied", description="You don't have the required permissions for this command.", color=discord.Color.dark_red())
            await interaction.response.send_message(embed=embed, ephemeral=True)

        elif isinstance(error, app_commands.CommandOnCooldown):
            embed = discord.Embed(
                title = f'Calm down!',
                description = f"Please try again after **{format_timespan(round(error.retry_after, 2))}**."
            )
            if interaction.guild:
                 embed.set_author(name = interaction.guild.name, icon_url = interaction.guild.icon.url if interaction.guild.icon else None)

            await interaction.response.send_message(embed=embed, ephemeral=True)
            
        elif isinstance(error, app_commands.BotMissingPermissions):
            embed = discord.Embed(
                title = f'<:warn:1310784890870169651> Missing Permissions!',
                description = f"I don't have sufficient permissions to run this command!\nPlease contact an Admin+ about the same."
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)

        elif isinstance(error, app_commands.CheckFailure):
            # Custom checks often send their own messages (e.g. helpers.py _guard)
            # Only send a fallback if they haven't to avoid double responses
            if not interaction.response.is_done():
                embed = discord.Embed(title="<:warn:1310784890870169651> Access Denied", description="You do not have permission to use this command.", color=discord.Color.dark_red())
                await interaction.response.send_message(embed=embed, ephemeral=True)

        else:
            # Generic/Unknown Error fallback
            cmd_name = interaction.command.qualified_name if interaction.command else "unknown"
            print(f"Ignoring exception in command /{cmd_name}: {error}")
            traceback.print_exception(type(error), error, error.__traceback__)
            try:
                if not interaction.response.is_done():
                    embed = discord.Embed(title="❌ Error", description=f"An unexpected error occurred:\n`{error}`", color=discord.Color.red())
                    await interaction.response.send_message(embed=embed, ephemeral=True)
                else:
                    embed = discord.Embed(title="❌ Error", description=f"An unexpected error occurred:\n`{error}`", color=discord.Color.red())
                    await interaction.followup.send(embed=embed, ephemeral=True)
            except Exception:
                pass

async def setup(bot):
    await bot.add_cog(SlashErrors(bot))
