import discord
from discord.ext import commands
from discord import app_commands
from typing import Optional


def _shorten_field(s: Optional[str], limit: int = 1024) -> str:
    """Ensure embed field values do not exceed Discord's 1024-char limit."""
    if not s:
        return "*[No Content]*"
    s = str(s)
    if len(s) <= limit:
        return s
    return s[: limit - 1] + "…"


THREAD_ID = 1305283508129890408
REQUIRED_ROLES = {982992302651899934, 1274135005886414848, 1270097330934386791, 1127585799433633862, 982593948482670592, 982552003043553280}


class ThreadMemberManagement(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_thread_member_join(self, member: discord.ThreadMember):
        if member.thread.id != THREAD_ID:
            return

        guild_member = member.thread.guild.get_member(member.id)
        if guild_member is None:
            return

        if not any(role.id in REQUIRED_ROLES for role in guild_member.roles):
            try:
                await member.thread.remove_user(guild_member)
                print(f"Removed {guild_member} from thread {member.thread.name} due to lack of required roles.")
            except Exception as e:
                print(f"Failed to remove {guild_member}: {e}")

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot:
            return
        if isinstance(before.channel, discord.DMChannel):
            return
        if before.content == after.content:
            return

        log_channel = self.bot.get_channel(982571910929977394)
        if not log_channel:
            return

        embed = discord.Embed(
            title="✏️ Message Edited",
            color=discord.Color.orange(),
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="User", value=f"**Name:** {before.author}\n**Mention:** {before.author.mention}\n**ID:** {before.author.id}", inline=True)
        embed.add_field(name="Channel", value=f"**Name:** {before.channel.name}\n**Mention:** {before.channel.mention}\n**ID:** {before.channel.id}", inline=True)
        embed.add_field(name="Message Timestamp", value=f"<t:{int(before.created_at.timestamp())}:F>", inline=False)
        embed.add_field(name="Before", value=_shorten_field(before.content), inline=False)
        embed.add_field(name="After", value=_shorten_field(after.content), inline=False)
        embed.set_footer(text=f"Message ID: {before.id}")

        files = [await attachment.to_file() for attachment in after.attachments]
        await log_channel.send(embed=embed, files=files)

    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot:
            return
        if isinstance(message.channel, discord.DMChannel):
            return

        log_channel = self.bot.get_channel(1085613963116552283)
        if not log_channel:
            return

        embed = discord.Embed(
            title="🗑️ Message Deleted",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="User", value=f"**Name:** {message.author}\n**Mention:** {message.author.mention}\n**ID:** {message.author.id}", inline=True)
        embed.add_field(name="Channel", value=f"**Name:** {message.channel.name}\n**Mention:** {message.channel.mention}\n**ID:** {message.channel.id}", inline=True)
        embed.add_field(name="Message Timestamp", value=f"<t:{int(message.created_at.timestamp())}:F>", inline=False)
        embed.add_field(name="Message", value=_shorten_field(message.content), inline=False)
        embed.set_footer(text=f"Message ID: {message.id}")

        files = [await attachment.to_file() for attachment in message.attachments]
        await log_channel.send(embed=embed, files=files)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages):
        log_channel = self.bot.get_channel(1085613963116552283)
        if not log_channel:
            return

        for message in messages:
            embed = discord.Embed(
                title="🗑️ Bulk Message Deleted",
                description=f"**Message from {message.author} in #{message.channel.name}**",
                color=discord.Color.red(),
                timestamp=discord.utils.utcnow()
            )
            embed.add_field(name="Message Content", value=_shorten_field(message.content), inline=False)
            embed.add_field(name="Message Timestamp", value=f"<t:{int(message.created_at.timestamp())}:F>", inline=False)
            embed.set_footer(text=f"Message ID: {message.id}")

            files = [await attachment.to_file() for attachment in message.attachments]
            await log_channel.send(embed=embed, files=files)


async def setup(bot):
    await bot.add_cog(ThreadMemberManagement(bot))
