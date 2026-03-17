# cogs/infra/appsync.py
import discord
from discord.ext import commands

class AppSync(commands.Cog):
    def __init__(self, bot): 
        self.bot = bot
        self._done = False

    @commands.Cog.listener()
    async def on_ready(self):
        if self._done:
            return
        try:
            # Sync global commands to Discord
            cmds = await self.bot.tree.sync()
            print(f"🌐 Global-sync: {len(cmds)} commands")
            
            # Sync main guild (fixes stale guild-specific commands)
            guild_id = 982182985862377522
            g_cmds = await self.bot.tree.sync(guild=discord.Object(id=guild_id))
            print(f"🏠 Guild-sync: {len(g_cmds)} commands")
        except Exception as e:
            print(f"❌ Global sync failed: {e}")
        self._done = True

async def setup(bot):
    await bot.add_cog(AppSync(bot))
