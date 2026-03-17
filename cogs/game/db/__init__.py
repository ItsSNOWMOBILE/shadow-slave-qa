# cogs/game/db/__init__.py  (or cogs/game/db/ready.py)
from nextcord.ext import commands
from .db import init_db

class DBReady(commands.Cog):
    def __init__(self, bot): self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        await init_db()

def setup(bot): bot.add_cog(DBReady(bot))
