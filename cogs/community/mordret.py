import discord
from discord.ext import commands, tasks
from discord import Interaction, app_commands
from discord.utils import get
from helpers import is_eman
import time

class GameCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.secret_word = None  
        self.reflections_thread_name = "House Of Nothing"  
        self.valid_users = set()  
        self.dead_role_name = "Dead"
        self.dead_players = set()  
        self.cooldown_time = 420  
        self.kill_channel_id = 1285269037831422003  
        self.category_id = 982238303724138516  
        self.report_cooldowns = {}
        self.pinged_users = {} # Added to track pinged users if needed, though not fully used in original snippet logic completely

        self.resurrect_players.start()

    def cog_unload(self):
        self.resurrect_players.cancel()

    mordret_group = app_commands.Group(name="mordret", description="Mordret event hub: set secret word, report suspects, and manage the session.")

    @mordret_group.command(name="word", description="Set the secret word for Mordret possession")
    @app_commands.check(is_eman)
    async def setword(self, interaction: Interaction, word: str):
        self.secret_word = word.lower()
        await interaction.response.send_message(f"The secret word has been set to: {self.secret_word}")

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or self.secret_word is None:
            return

        reflections_thread = discord.utils.get(message.guild.threads, name=self.reflections_thread_name)
        if reflections_thread:
            if message.author.id in self.valid_users:
                return

        if self.secret_word in message.content.lower():
            if reflections_thread is None:
                category = discord.utils.get(message.guild.categories, id=self.category_id)
                if category:
                    text_channel = category.text_channels[0] if category.text_channels else None
                    if text_channel:
                         # create thread
                        reflections_thread = await text_channel.create_thread(
                            name=self.reflections_thread_name,
                            type=discord.ChannelType.private_thread,
                            auto_archive_duration=1440,
                            invitable=False
                        )

            self.valid_users.add(message.author.id)  
            
            if reflections_thread:
                await reflections_thread.add_user(message.author)
                await reflections_thread.send(f"{message.author.mention} has been taken by Mordret! The word is ``{self.secret_word}``.")
            else:
                await message.channel.send("Error: Could not create or find the Reflections thread.")

    @commands.Cog.listener()
    async def on_thread_member_join(self, member: discord.ThreadMember):
        thread = member.thread

        if thread.name != self.reflections_thread_name:
            return

        # Fetch member object
        try:
            guild_member = await thread.guild.fetch_member(member.id)
        except (discord.NotFound, discord.HTTPException):
            return

        mod_role = get(thread.guild.roles, name="Moderators")
        mod_role2 = thread.guild.get_role(1312129330406752288)
        
        if guild_member.bot or (mod_role and mod_role in guild_member.roles) or (mod_role2 and mod_role2 in guild_member.roles):
            return  

        if member.id not in self.valid_users:
            await thread.remove_user(guild_member) # remove_user takes Member

            # Logic for warning inviter (if tracked) logic from original code partially implied
            if member.id in self.pinged_users:
                inviter_id = self.pinged_users[member.id]
                inviter = await thread.guild.fetch_member(inviter_id)
                if inviter:
                    await thread.send(f"{inviter.mention}, you are not allowed to invite others to this thread.")

            self.pinged_users.pop(member.id, None)

    def is_on_cooldown(self, user_id):
        """Check if a user is still on cooldown."""
        if user_id in self.report_cooldowns:
            last_report_time = self.report_cooldowns[user_id]
            if time.time() - last_report_time < self.cooldown_time:
                return True
        return False

    def set_cooldown(self, user_id):
        """Set the cooldown for a user."""
        self.report_cooldowns[user_id] = time.time()

    @mordret_group.command(name="sus", description="Report a suspicious person")
    async def sus(self, interaction: Interaction, member: discord.Member):
        user_id = interaction.user.id
        
        if self.is_on_cooldown(user_id):
            remaining_time = int(self.cooldown_time - (time.time() - self.report_cooldowns[user_id]))
            minutes, seconds = divmod(remaining_time, 60)
            await interaction.response.send_message(f"You are on cooldown! You can use this command again in {minutes} minutes and {seconds} seconds.", ephemeral=True)
            return

        dead_role = discord.utils.get(interaction.guild.roles, name=self.dead_role_name)
        kill_channel = self.bot.get_channel(self.kill_channel_id)
        # report_channel = self.bot.get_channel(1285140793811533907)
        mod_role = discord.utils.get(interaction.guild.roles, name="Moderators")

        if self.secret_word is None:
            await interaction.response.send_message("Error: The secret word has not been set.", ephemeral=True)
            return

        if dead_role in interaction.user.roles:
            await interaction.response.send_message("Error: You cannot report someone as suspicious if you are already dead.", ephemeral=True)
            return
        if member.guild_permissions.administrator or mod_role in member.roles:
            await interaction.response.send_message("Error: You cannot sus out a staff member.", ephemeral=True)
            return
        if not dead_role:
            await interaction.response.send_message("Error: Dead role not set up properly.", ephemeral=True)
            return

        reflections_thread = discord.utils.get(interaction.guild.threads, name=self.reflections_thread_name)
        
        if reflections_thread:
            reflection_members = [m.id for m in await reflections_thread.fetch_members()]
            
            if member.id in reflection_members:
                await member.add_roles(dead_role)
                self.dead_players.add(member.id)  
                await kill_channel.send(f"{member.mention} was a Reflection! They are now dead. They were reported by {interaction.user.mention}.")
                await interaction.response.send_message(f'Sucessfully reported {member.mention}', ephemeral=True)
            else:
                await interaction.user.add_roles(dead_role)
                self.dead_players.add(interaction.user.id)  
                await kill_channel.send(f"{interaction.user.mention} falsely accused {member.mention} and is now dead.")
                await interaction.response.send_message(f'Sucessfully reported {member.mention}', ephemeral=True)
            
            self.set_cooldown(user_id)
        else:
            await interaction.response.send_message("Error: Reflections thread not found.", ephemeral=True)

    @tasks.loop(hours=24)  
    async def resurrect_players(self):
        kill_channel = self.bot.get_channel(self.kill_channel_id)
        if not kill_channel: return

        for guild in self.bot.guilds:
            dead_role = get(guild.roles, name=self.dead_role_name)
            if not dead_role:
                continue

            for member in guild.members:
                if dead_role in member.roles:
                    await member.remove_roles(dead_role)

            self.dead_players.clear()
            
            reflections_thread = discord.utils.get(guild.threads, name=self.reflections_thread_name)
            if reflections_thread:
                await reflections_thread.delete()

            self.valid_users.clear()
            await kill_channel.send(f"All dead players have been resurrected. The game is now restarting.")
    
    @resurrect_players.before_loop
    async def before_resurrect(self):
        await self.bot.wait_until_ready()

    @mordret_group.command(name="reset", description="Manually reset the resurrection task")
    @app_commands.check(is_eman)
    async def reset_task(self, interaction: Interaction):
        self.resurrect_players.restart()
        await interaction.response.send_message("The resurrection task has been reset and will start again shortly.")

async def setup(bot):
    await bot.add_cog(GameCog(bot))
