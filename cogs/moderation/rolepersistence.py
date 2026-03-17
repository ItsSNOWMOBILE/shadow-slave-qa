import asyncio
import logging

import aiosqlite
import discord
from discord.ext import commands

logger = logging.getLogger(__name__)

DB_PATH = "data/user_roles.db"


class RolePersistence(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_roles (
                    user_id INTEGER PRIMARY KEY,
                    roles TEXT
                )
            """)
            await db.commit()

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        restricted_role = member.guild.get_role(1301644329231581235)

        roles_to_store = []
        for r in member.roles:
            if r.id in [1141869498215968808, member.guild.id]:
                continue
            if restricted_role and r.position >= restricted_role.position:
                continue
            roles_to_store.append(r.id)

        roles_string = ",".join(map(str, roles_to_store))
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "REPLACE INTO user_roles (user_id, roles) VALUES (?, ?)",
                (member.id, roles_string)
            )
            await db.commit()

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        await asyncio.sleep(2)  # Allow role cache to update

        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT roles FROM user_roles WHERE user_id = ?", (member.id,)
            ) as cursor:
                result = await cursor.fetchone()

        if not result or not result[0]:
            return

        role_ids = [int(rid) for rid in result[0].split(",") if rid.isdigit()]
        roles_to_reassign = []

        for rid in role_ids:
            if rid in [1141869498215968808, member.guild.id]:
                continue
            role = member.guild.get_role(rid)
            if role:
                roles_to_reassign.append(role)

        if roles_to_reassign:
            try:
                await member.add_roles(*roles_to_reassign)
            except discord.NotFound:
                logger.warning("[RolePersistence] Some roles not found when restoring for %s.", member.name)
            except discord.HTTPException as e:
                logger.error("[RolePersistence] Failed to add roles to %s: %s", member.name, e)

        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("DELETE FROM user_roles WHERE user_id = ?", (member.id,))
            await db.commit()


async def setup(bot):
    await bot.add_cog(RolePersistence(bot))
