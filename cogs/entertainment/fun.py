import discord
from discord import app_commands, Interaction, ButtonStyle
from discord.ext import commands
from discord.ui import LayoutView, Container, Section, TextDisplay, Button
from helpers import is_hstaff

class FbanLayout(LayoutView):
    def __init__(self, target: discord.Member, author: discord.Member):
        super().__init__(timeout=None)  # Never timeout - Press F forever!
        self.target = target
        self.author = author
        self.respects = []
        self.update_content()

    def update_content(self):
        self.clear_items()
        container = Container(accent_color=discord.Color.red())
        
        container.add_item(TextDisplay("# 🔨 HAMMER DOWN!"))
        
        msg = f"**{self.target.mention}** has been struck by the Ban Hammer!\nBanished to the Shadow Realm by **{self.author.mention}**."
        
        # Interactive "Press F" button
        # Remove custom_id to allow dynamic instance callback binding
        btn = Button(label="Press F to Pay Respects", style=ButtonStyle.secondary)
        btn.callback = self.f_callback
        
        container.add_item(Section(msg, accessory=btn))
        
        if self.respects:
             names = ", ".join(self.respects)
             container.add_item(TextDisplay(f"**Respects Paid By:**\n{names}"))

        self.add_item(container)

    async def f_callback(self, interaction: Interaction):
        val = interaction.user.mention
        if val not in self.respects:
            self.respects.append(val)
            self.update_content()
            await interaction.response.edit_message(view=self)
        else:
            await interaction.response.send_message("You already paid respects.", ephemeral=True)

class FunCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name='fban', description='(Fun) Smite a user with a dramatic faux-ban message.')
    @app_commands.check(is_hstaff)
    @app_commands.describe(user="The user to smite")
    async def fban(self, interaction: Interaction, user: discord.Member):
        """
        Fake ban command for staff to poke fun at users.
        """
        await interaction.response.send_message(view=FbanLayout(user, interaction.user))

async def setup(bot):
    await bot.add_cog(FunCog(bot))