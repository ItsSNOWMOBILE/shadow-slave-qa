import asyncio
import io

import aiohttp
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands
from discord.ui import View, Button
from helpers import async_retry


class Starboard(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db_path = "data/starboard.db"
        self.processed_reactions = set()
        self.lock = asyncio.Lock()

    async def cog_load(self):
        await self.initialize_database()

    async def initialize_database(self):
        """Initialize the database to track already posted fanart."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS fanart_posts (
                    message_id INTEGER PRIMARY KEY,
                    posted_to_showcase BOOLEAN DEFAULT 0,
                    posted_to_channel BOOLEAN DEFAULT 0
                )
                """
            )
            await db.commit()

    async def log_post(self, message_id: int, showcase: bool = False, channel: bool = False):
        """Log a fanart post as posted to avoid duplication."""
        async with aiosqlite.connect(self.db_path) as db:
            if showcase:
                await db.execute(
                    "INSERT INTO fanart_posts (message_id, posted_to_showcase) VALUES (?, 1)"
                    " ON CONFLICT(message_id) DO UPDATE SET posted_to_showcase = 1",
                    (message_id,),
                )
            if channel:
                await db.execute(
                    "INSERT INTO fanart_posts (message_id, posted_to_channel) VALUES (?, 1)"
                    " ON CONFLICT(message_id) DO UPDATE SET posted_to_channel = 1",
                    (message_id,),
                )
            await db.commit()

    async def is_posted(self, message_id: int, showcase: bool = False, channel: bool = False) -> bool:
        """Check if a fanart post has already been logged."""
        async with aiosqlite.connect(self.db_path) as db:
            if showcase:
                async with db.execute(
                    "SELECT posted_to_showcase FROM fanart_posts WHERE message_id = ?",
                    (message_id,),
                ) as cursor:
                    result = await cursor.fetchone()
                    return bool(result and result[0])
            if channel:
                async with db.execute(
                    "SELECT posted_to_channel FROM fanart_posts WHERE message_id = ?",
                    (message_id,),
                ) as cursor:
                    result = await cursor.fetchone()
                    return bool(result and result[0])
        return False

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or message.channel.id != 982239318309474344:
            return

        role_id = 1304226785990283325
        if not any(role.id == role_id for role in message.author.roles):
            return

        if not message.attachments:
            return

        try:
            await message.add_reaction("⭐")
        except Exception as e:
            print(f"Failed to react to message: {e}")

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        if payload.emoji.name != "⭐" or payload.channel_id != 982239318309474344:
            return

        channel = self.bot.get_channel(payload.channel_id)
        if channel is None:
            return

        try:
            message = await async_retry(channel.fetch_message, payload.message_id)
        except (discord.DiscordServerError, discord.HTTPException):
            return

        if message is None:
            return

        await self.process_reaction(message, payload.emoji.name)

    async def process_reaction(self, message, emoji):
        if emoji != "⭐" or message.channel.id != 982239318309474344:
            return

        async with self.lock:
            if message.id in self.processed_reactions:
                return
            self.processed_reactions.add(message.id)

        reaction_count = next((r.count for r in message.reactions if r.emoji == "⭐"), 0)

        if reaction_count >= 10 and not await self.is_posted(message.id, showcase=True):
            showcase_thread = self.bot.get_channel(1311403635967660064)
            await self.post_to_showcase(message, showcase_thread)
            await self.log_post(message.id, showcase=True)

        if reaction_count >= 75 and not await self.is_posted(message.id, channel=True):
            showcase_channel = self.bot.get_channel(1311403403821191178)
            role_ping = "<@&1311405240506908692>"
            await self.post_to_channel(message, showcase_channel, role_ping)
            await self.log_post(message.id, channel=True)

        await asyncio.sleep(5)
        async with self.lock:
            self.processed_reactions.discard(message.id)

    async def post_to_showcase(self, message, thread):
        """Post a fanart to the showcase thread."""
        if thread:
            showcase_thread = self.bot.get_channel(1330678332337029191)
            if showcase_thread and message.author not in showcase_thread.members:
                try:
                    await async_retry(showcase_thread.add_user, message.author)
                except:
                    pass

            text, view, files = await self.create_text_with_button(message)
            await async_retry(thread.send, content=text, view=view, files=files)
        else:
            print("Showcase thread not found.")

    async def post_to_channel(self, message, channel, role_ping):
        """Post a fanart to the showcase channel with a role ping."""
        if channel:
            text, view, files = await self.create_text_with_button(message)
            await async_retry(channel.send, content=f"{role_ping}\n{text}", view=view, files=files)
        else:
            print("Showcase channel not found.")

    async def create_text_with_button(self, message):
        """Create a text message for fanart with a button to view the original message."""
        artist_message = discord.utils.escape_mentions(message.content or "No message provided")
        quoted_message = "\n".join(f"> {line}" for line in artist_message.split("\n"))

        text = (
            f"> - **Artist:** {message.author.mention}\n"
            f"> - **Artist's Message:**\n{quoted_message}"
        )

        files = []
        if message.attachments:
            async with aiohttp.ClientSession() as session:
                for attachment in message.attachments:
                    async with session.get(attachment.url) as resp:
                        if resp.status == 200:
                            data = io.BytesIO(await resp.read())
                            files.append(discord.File(data, filename=attachment.filename))

        url = f"https://discord.com/channels/{message.guild.id}/{message.channel.id}/{message.id}"
        view = View()
        view.add_item(Button(label="View Original", url=url, style=discord.ButtonStyle.link))

        return text, view, files


async def setup(bot):
    await bot.add_cog(Starboard(bot))
