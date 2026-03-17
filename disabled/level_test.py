import time
import io
import aiohttp
import nextcord
from nextcord import Interaction
import aiosqlite
from helpers import create_level_image, is_specialist, generate_rank_card
from nextcord.ext import commands, application_checks

def xp_for_level(level: int) -> int:
    """Calculate the total XP required to reach a given level."""
    return 140 * (level ** 2) - 100 * level

class RankXP(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = None
        # Initialize the database asynchronously.
        self.bot.loop.create_task(self.init_db())
        self.session = aiohttp.ClientSession()

    async def init_db(self):
        """Initializes the database and creates necessary tables if they do not exist."""
        self.db = await aiosqlite.connect("maki.db")
        # Table to store user XP data.
        await self.db.execute('''
            CREATE TABLE IF NOT EXISTS xp_data (
                user_id INTEGER PRIMARY KEY,
                xp INTEGER NOT NULL DEFAULT 0,
                level INTEGER NOT NULL DEFAULT 0,
                last_message_time REAL NOT NULL DEFAULT 0
            );
        ''')
        # Table to store allowed channels/categories.
        await self.db.execute('''
            CREATE TABLE IF NOT EXISTS allowed_channels (
                id INTEGER PRIMARY KEY,
                type TEXT NOT NULL CHECK(type IN ('channel', 'category'))
            );
        ''')
        await self.db.commit()

    async def get_allowed_channels(self):
        """Retrieves allowed channel and category IDs from the database."""
        allowed_channels = set()
        allowed_categories = set()
        async with self.db.execute("SELECT id, type FROM allowed_channels") as cursor:
            async for row in cursor:
                if row[1] == "channel":
                    allowed_channels.add(row[0])
                elif row[1] == "category":
                    allowed_categories.add(row[0])
        return allowed_channels, allowed_categories

    @commands.Cog.listener()
    async def on_message(self, message: nextcord.Message):
        if message.author.bot:
            return

        # Check allowed channels/categories from DB.
        allowed_channels, allowed_categories = await self.get_allowed_channels()
        if allowed_channels or allowed_categories:
            channel_allowed = False
            if allowed_channels and message.channel.id in allowed_channels:
                channel_allowed = True
            if allowed_categories and message.channel.category and message.channel.category.id in allowed_categories:
                channel_allowed = True
            if not channel_allowed:
                return

        now = time.time()

        # Retrieve the user's XP data.
        async with self.db.execute("SELECT xp, level, last_message_time FROM xp_data WHERE user_id = ?", (message.author.id,)) as cursor:
            row = await cursor.fetchone()

        if row is None:
            xp, level, last_time = 0, 0, 0
        else:
            xp, level, last_time = row

        # Enforce the 15-second cooldown.
        if now - last_time < 15:
            return

        xp += 20  # Award XP.
        leveled_up = False
        # Check if the user has enough XP to level up one or more times.
        while xp >= xp_for_level(level + 1):
            level += 1
            leveled_up = True

        # Insert or update the user data.
        if row is None:
            await self.db.execute(
                "INSERT INTO xp_data (user_id, xp, level, last_message_time) VALUES (?, ?, ?, ?)",
                (message.author.id, xp, level, now)
            )
        else:
            await self.db.execute(
                "UPDATE xp_data SET xp = ?, level = ?, last_message_time = ? WHERE user_id = ?",
                (xp, level, now, message.author.id)
            )
        await self.db.commit()

        if leveled_up:
            # Retrieve the channel where level-up messages should be sent.
            levelup_channel = self.bot.get_channel(1003745580083847261)
            if levelup_channel is None:
                try:
                    levelup_channel = await self.bot.fetch_channel(1003745580083847261)
                except Exception as e:
                    print(f"Error fetching level-up channel: {e}")
                    return

            # Prepare the level-up image.
            avatar_url = str(message.author.display_avatar.url)
            colored_roles = [role for role in message.author.roles if role.color.value]
            if colored_roles:
                highest_colored_role = max(colored_roles, key=lambda r: r.position)
                role_color = (highest_colored_role.color.r, highest_colored_role.color.g, highest_colored_role.color.b, 255)
            else:
                role_color = (0, 255, 160, 255)  # Default teal.

            try:
                img_buffer = create_level_image(avatar_url, level, role_color)
            except Exception as e:
                print("Error generating level-up image:", e)
                return

            file = nextcord.File(img_buffer, filename="level_card.png")
            await levelup_channel.send(
                f":tada: **{message.author.mention} just advanced to level {level}!**",
                file=file
            )

    @nextcord.slash_command(
        name="setallowed", 
        description="Sets the allowed channels and categories for XP awards."
    )
    @application_checks.check(is_specialist)
    async def set_allowed(
        self, 
        interaction: Interaction, 
        channels: nextcord.abc.GuildChannel = nextcord.SlashOption(
            description="Channels", 
            required=False, 
            channel_types=[nextcord.ChannelType.text]
        ),
        categories: nextcord.CategoryChannel = nextcord.SlashOption(
            description="Categories", 
            required=False
        )
    ):
        """
        Sets the allowed channels and categories for XP awards.
        If no channels or categories are provided, the allowed lists are cleared.
        """
        # Clear the existing allowed channels/categories.
        await self.db.execute("DELETE FROM allowed_channels")
        
        if channels:
            await self.db.execute(
                "INSERT INTO allowed_channels (id, type) VALUES (?, ?)", 
                (channels.id, "channel")
            )
        
        if categories:
            await self.db.execute(
                "INSERT INTO allowed_channels (id, type) VALUES (?, ?)", 
                (categories.id, "category")
            )
        
        await self.db.commit()
        await interaction.send("Allowed channels and categories have been updated.")

    @nextcord.command(name="profile", description="Show your rank card!")
    async def profile(self, interaction: nextcord.Interaction):
        # Retrieve XP data from the database.
        async with self.bot.db.execute(
            "SELECT xp, level FROM xp_data WHERE user_id = ?", (interaction.user.id,)
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            await interaction.response.send_message("You haven't earned any XP yet!", ephemeral=True)
            return

        total_xp, level = row
        xp_current = total_xp - xp_for_level(level)
        xp_needed = xp_for_level(level + 1) - xp_for_level(level)

        # Calculate rank by counting users with a higher level or, if levels are equal, a higher XP.
        # This assumes that a user with the same level but higher total XP should be ranked higher.
        async with self.bot.db.execute(
            """
            SELECT COUNT(*) FROM xp_data 
            WHERE level > ? OR (level = ? AND xp > ?)
            """,
            (level, level, total_xp)
        ) as cursor:
            result = await cursor.fetchone()
        rank_position = result[0] + 1  # Rank is 1-indexed

        # Download the user's avatar.
        avatar_url = interaction.user.display_avatar.url
        async with self.session.get(avatar_url) as r:
            if r.status != 200:
                await interaction.response.send_message("Could not download avatar image.", ephemeral=True)
                return
            avatar_bytes = await r.read()
        # PIL can open file-like objects so we use BytesIO.
        avatar_file = io.BytesIO(avatar_bytes)
        avatar_file.seek(0)

        # Generate the rank card image.
        card_image = generate_rank_card(
            username=interaction.user.name,
            rank=f"#{rank_position}",  # Using the computed rank position
            level=str(level),
            experience=xp_current,
            max_experience=xp_needed,
            avatar_path=avatar_file,       # Passing the BytesIO object instead of a file path
            background_path="background.jpg",  # Path to your background image
            font_path="font.ttf"               # Path to your font file
        )

        # Save the generated card to an in-memory buffer.
        buffer = io.BytesIO()
        card_image.save(buffer, format="PNG")
        buffer.seek(0)

        # Create a discord.File from the buffer and send it.
        file = nextcord.File(fp=buffer, filename="rank_card.png")
        await interaction.response.send_message(file=file)
    def cog_unload(self):
        """Ensures the database connection is closed when the cog is unloaded."""
        if self.db:
            self.bot.loop.create_task(self.db.close())

def setup(bot: commands.Bot):
    bot.add_cog(RankXP(bot))
