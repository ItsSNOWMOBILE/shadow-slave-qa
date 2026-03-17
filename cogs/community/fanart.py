import discord
from discord import app_commands, Interaction, ButtonStyle
from discord.ext import commands
from discord.ui import View, Button
from typing import Optional

from helpers import is_fstaff  # Permissions

# ────────────────────────────────────────────────────────────────────────────────
# Views
# ────────────────────────────────────────────────────────────────────────────────

class EditFanartView(View):
    """Simple view containing a Link Button to the original art source."""
    def __init__(self, original_url: str):
        super().__init__()
        # Link buttons do not need persistence/timeout handling
        self.add_item(Button(label="View Original", url=original_url, style=ButtonStyle.link))

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class FanartManager(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    fanart_group = app_commands.Group(name="fanart", description="Manage fanart posts.")

    @fanart_group.command(name="edit", description="Edit the bot's fanart post (Artist, URL, Content).")
    @app_commands.check(is_fstaff)
    @app_commands.describe(
        message_id="The ID of the bot message to edit",
        artist="The correct artist",
        original_url="The new Source URL",
        channel="Channel/Thread (defaults to current)",
        new_message="The artist's message/caption"
    )
    async def edit_fanart(
        self,
        interaction: Interaction,
        message_id: str,
        artist: discord.Member,
        original_url: str,
        channel: Optional[discord.abc.GuildChannel] = None,
        new_message: str = None
    ):
        """
        Updates a fanart showcase message with new metadata and buttons.
        """
        # 1. Resolve Channel
        target_channel = channel or interaction.channel
        
        # Ensure it's a valid channel type for fetching messages
        if not isinstance(target_channel, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(f"❌ Invalid channel type: {target_channel.mention}", ephemeral=True)

        try:
            # 2. Fetch Message
            try:
                bot_message = await target_channel.fetch_message(int(message_id))
            except ValueError:
                return await interaction.response.send_message("❌ Message ID must be a number.", ephemeral=True)
            except discord.NotFound:
                return await interaction.response.send_message("❌ Message not found in that channel.", ephemeral=True)

            # 3. Format Content
            # Handle multi-line quotes for the description
            caption_text = new_message or "No message provided."
            quoted_caption = "\n".join([f"> {line}" for line in caption_text.split("\n")])
            
            updated_content = (
                f"> - **Artist:** {artist.mention}\n"
                f"> - **Artist's Message:**\n{quoted_caption}"
            )

            # 4. Update View (Button)
            view = EditFanartView(original_url)

            # 5. Execute Edit
            await bot_message.edit(content=updated_content, view=view)
            await interaction.response.send_message(f"<:success:1364819193203261450> Fanart post updated in {target_channel.mention}.", ephemeral=True)

        except discord.Forbidden:
            await interaction.response.send_message("❌ I do not have permission to edit messages in that channel.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ An error occurred: {e}", ephemeral=True)

async def setup(bot):
    await bot.add_cog(FanartManager(bot))