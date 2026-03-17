import aiosqlite
import time
import discord
from discord.ext import commands

class LevelingCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db_path = "data/leveling.db"

    async def cog_load(self):
        await self.setup_database()

    async def setup_database(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS message_counts (
                    user_id INTEGER PRIMARY KEY,
                    count INTEGER DEFAULT 0,
                    last_message_time REAL DEFAULT 0
                )
            """)
            await db.commit()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return  # Ignore bot messages

        user_id = message.author.id
        current_time = time.time()

        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT count, last_message_time FROM message_counts WHERE user_id = ?", (user_id,)) as cursor:
                result = await cursor.fetchone()

            if result:
                message_count, last_message_time = result
                if current_time - last_message_time < 15:
                    return  # Ignore messages sent less than 15 seconds apart
            else:
                message_count = 0

            # Update the message count and timestamp
            await db.execute("""
                INSERT INTO message_counts (user_id, count, last_message_time)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET 
                    count = count + 1, 
                    last_message_time = ?
            """, (user_id, message_count + 1, current_time, current_time))
            await db.commit()

            # Fetch the updated message count
            async with db.execute("SELECT count FROM message_counts WHERE user_id = ?", (user_id,)) as cursor:
                 updated_row = await cursor.fetchone()
                 updated_count = updated_row[0] if updated_row else 0

        # Check and award the role if the user reaches 60 messages
        if updated_count == 60:
            await self.check_and_award_role(message.author, message.guild)

    async def check_and_award_role(self, member: discord.Member, guild: discord.Guild):
        roles_config = {
            "level_roles": [
                1003743224076185692, 1003742973516853252, 1003742712467574846,
                1003742283960692827, 1003742026761785436, 1003741542424526998,
                1003740980610089050
            ],
            "jail_roles": [1310404855034155071, 1184998536744538172],
            "award_role": 1153466567011602472
        }

        # Check if the user already has any level roles
        if any(role.id in roles_config["level_roles"] for role in member.roles):
            return

        # Check if the user is quarantined/in jail
        if any(role.id in roles_config["jail_roles"] for role in member.roles):
            return

        # Assign the award role
        award_role = guild.get_role(roles_config["award_role"])
        if award_role and award_role not in member.roles:
            await member.add_roles(award_role)

async def setup(bot):
    await bot.add_cog(LevelingCog(bot))