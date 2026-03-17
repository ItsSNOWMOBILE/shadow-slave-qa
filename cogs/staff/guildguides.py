import discord
from discord.ext import commands
from discord import Interaction, app_commands, ButtonStyle
from discord.ui import Modal, TextInput, View, Button
import aiosqlite
import datetime
import logging

from core.config import config
from helpers import is_staff_or_guide, get_role_id

# ────────────────────────────────────────────────────────────────────────────────
# Configuration & Constants
# ────────────────────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)

# Text Content for Rules
RULES_DATA = {
    "1": {
        "title": "Rule 1: Be Polite and Kind",
        "description": "> Avoid religious, political, and other controversial discussions. No bullying, harassment, discrimination or hate speech. Do not flirt with others. Do not dox or ask for any personal information. All criticism should be thoughtful and civil."
    },
    "2": {
        "title": "Rule 2: Stay Family Friendly",
        "description": "> Do not swear. Avoid all crass language. Do not use acronyms or attempt to censor your swear words. Avoid suggestive or sexual jokes, topics, and images. Do not refer to or describe characters in a demeaning way. Keep this server clean for readers of all ages."
    },
    "3": {
        "title": "Rule 3: No Piracy",
        "description": "> Do not promote pirated content or sources for any of Guilty's books. Do not attempt to justify or debate the ethics of piracy. Shadow Slave is licensed by Webnovel.com."
    },
    "4": {
        "title": "Rule 4: English Only",
        "description": "> Please stick to English in this server. It is difficult for moderators to moderate conversations in other languages."
    },
    "5": {
        "title": "Rule 5: Spoiler Etiquette",
        "description": "> Do not talk about Shadow Slave outside of the Shadow Slave channels. Use the dedicated forum for non-caught-up discussions."
    },
    "6": {
        "title": "Rule 6: Follow Channel Rules",
        "description": "> Some channels have channel specific posting guidelines. Find them listed in the rules channel or pinned messages."
    },
    "7": {
        "title": "Rule 7: Hail Weaver",
        "description": "> Demon of Fate\n> \n> Firstborn\n> \n> of the -unknown-"
    },
}

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class RulesCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        
        # Cache staff roles for prefix command checks
        self.staff_roles = {
            get_role_id(key) for key in [
                "eman", "ticket_master", "mod", "senior_staff", "specialist", 
                "mod2", "fanart_mod", "reddit_mod", "guide",
                "fanart_mod_trial", "ticketmaster_trial", "mod_trial", "reddit_trial"
            ]
        }
        # Register persistent view
        self.bot.add_view(NominationView(self.bot))

    async def cog_load(self):
        async with aiosqlite.connect("data/guild_nominations.db") as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS nominations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    nominator_id INTEGER
                )
            """)
            await db.commit()

    # ────────────────────────────────────────────────────────────────────────────────
    # Helpers
    # ────────────────────────────────────────────────────────────────────────────────

    def _check_text_perms(self, ctx: commands.Context) -> bool:
        """Check permissions for text (prefix) commands."""
        if ctx.author.guild_permissions.administrator:
            return True
        return any(role.id in self.staff_roles for role in ctx.author.roles)

    async def _send_response(self, source, embed: discord.Embed, user: discord.Member = None, content: str = None):
        """Unified sender for Interaction and Context."""
        msg_kwargs = {"embed": embed}
        
        if content and user:
            msg_kwargs["content"] = f"{user.mention} {content}"
        elif user:
            msg_kwargs["content"] = user.mention
        elif content:
            msg_kwargs["content"] = content

        # Handle Interaction
        if isinstance(source, Interaction):
            await source.response.send_message(**msg_kwargs)
        # Handle Context (Prefix)
        elif isinstance(source, commands.Context):
            await source.send(**msg_kwargs)
            try:
                await source.message.delete()
            except discord.HTTPException:
                pass

    # ────────────────────────────────────────────────────────────────────────────────
    # Embed Factories
    # ────────────────────────────────────────────────────────────────────────────────

    def get_rule_embed(self, rule_number: str) -> discord.Embed:
        data = RULES_DATA.get(rule_number)
        if not data: return None
        
        embed = discord.Embed(title=data["title"], description=data["description"], color=discord.Color.blue())
        embed.description += "\n\n[Read the rest of the rules](https://discord.com/channels/982182985862377522/982236134807576627/1271195921975218348)"
        return embed

    def get_image_guidelines_embed(self) -> discord.Embed:
        desc = (
            "1. <#982239318309474344> is for human created fan art.\n"
            "2. <#1122410171445018656> is for seeking advice on WIP art.\n"
            "3. <#982239263808700426> is for Shadow Slave related AI images.\n"
            "4. <#1213923810219266100> is for video edits.\n"
            "5. <#1009735299871559720> is for memes."
        )
        embed = discord.Embed(title="Submission Guidelines", description=desc, color=discord.Color.gold())
        embed.set_footer(text="Check pins for specific guidelines.")
        return embed

    def get_shipping_embed(self) -> discord.Embed:
        desc = (
            "> Do not ship minors or biologically related characters. "
            "Be conscientious about large age gaps. Do not ship nightmare creatures "
            "with human characters. Be normal and earnest."
        )
        embed = discord.Embed(title="Shipping Rules", description=desc, color=discord.Color.pink())
        embed.set_footer(text="Check pins for full rules.")
        return embed

    def get_topic_embed(self, context_channel=None) -> discord.Embed:
        # Check context for smart redirect
        target_id = 1116065885338206248
        is_target = False
        
        if context_channel:
            # Check Direct ID
            if context_channel.id == target_id:
                is_target = True
            # Check Parent ID (for threads/posts)
            elif hasattr(context_channel, "parent_id") and context_channel.parent_id == target_id:
                 is_target = True
        
        if is_target:
             return self.get_fanfic_embed()

        embed = discord.Embed(description="Oh? It doesn't look like everybody is on topic...", color=discord.Color.red())
        embed.set_author(name="NobleQueenBee", icon_url="https://cdn.discordapp.com/avatars/339513008835395587/8e37bf6164bd78829c6fe897ced7a748.png")
        embed.set_image(url="https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExbm9jbHVwaWdnYjJlMjQwb3IxMnowZDMyZDk4bGZjMGdtZnppODczMyZlcD12MV9pbnRlcm5hbF9naWZfYnlfaWQmY3Q9Zw/lCdrwkfInVsuTUZWQ7/giphy.gif")
        return embed

    def get_fanfic_embed(self) -> discord.Embed:
        # Custom embed for back2fanfic
        embed = discord.Embed(description="Let's get back to the fanfic discussion!", color=discord.Color.blue())
        # Using the Ahad GIF provided
        url = "https://cdn.discordapp.com/attachments/1403774080703795291/1424439273184170117/Ahad_Muhammed_Sanaj_s_Video_-_Oct_5_2025-VEED.gif?ex=6967c9f3&is=69667873&hm=8890594b596b86347275248be45c102eb9181c644ad1e8ecabcc74388e82ebfd&"
        embed.set_image(url=url)
        return embed

    # ────────────────────────────────────────────────────────────────────────────────
    # Commands: Rules
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="rule", description="View a specific rule.")
    @app_commands.check(is_staff_or_guide)
    @app_commands.describe(rule="Rule number to view", user="Optional user to mention")
    @app_commands.choices(rule=[
        app_commands.Choice(name="Rule 1: Be Polite and Kind", value="1"),
        app_commands.Choice(name="Rule 2: Stay Family Friendly", value="2"),
        app_commands.Choice(name="Rule 3: No Piracy", value="3"),
        app_commands.Choice(name="Rule 4: English Only", value="4"),
        app_commands.Choice(name="Rule 5: Spoiler Etiquette", value="5"),
        app_commands.Choice(name="Rule 6: Follow Channel Rules", value="6"),
        app_commands.Choice(name="Rule 7: Hail Weaver!", value="7"),
    ])
    async def slash_rule(self, interaction: Interaction, rule: app_commands.Choice[str], user: discord.Member = None):
        embed = self.get_rule_embed(rule.value)
        await self._send_response(interaction, embed, user)

    @commands.command(name="rule")
    async def prefix_rule(self, ctx, rule: str, user: discord.Member = None):
        if not self._check_text_perms(ctx): return
        embed = self.get_rule_embed(rule)
        if embed: await self._send_response(ctx, embed, user)

    # ────────────────────────────────────────────────────────────────────────────────
    # Commands: Shipping
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="ships", description="Display shipping rules.")
    @app_commands.check(is_staff_or_guide)
    async def slash_ships(self, interaction: Interaction, user: discord.Member = None):
        await self._send_response(interaction, self.get_shipping_embed(), user)

    @commands.command(name="ships")
    async def prefix_ships(self, ctx, user: discord.Member = None):
        if not self._check_text_perms(ctx): return
        await self._send_response(ctx, self.get_shipping_embed(), user)

    # ────────────────────────────────────────────────────────────────────────────────
    # Commands: Topic (Back to SS)
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="topic", description="Remind users to stay on topic.")
    @app_commands.check(is_staff_or_guide)
    async def slash_topic(self, interaction: Interaction, user: discord.Member = None):
        await self._send_response(interaction, self.get_topic_embed(interaction.channel), user)

    @commands.command(name="back2ss", aliases=["topic"])
    async def prefix_back2ss(self, ctx, user: discord.Member = None):
        if not self._check_text_perms(ctx): return
        await self._send_response(ctx, self.get_topic_embed(ctx.channel), user)

    @app_commands.command(name="back2fanfic", description="Remind users to stay on fanfic topic.")
    @app_commands.check(is_staff_or_guide)
    async def slash_back2fanfic(self, interaction: Interaction, user: discord.Member = None):
        await self._send_response(interaction, self.get_fanfic_embed(), user)

    @commands.command(name="back2fanfic")
    async def prefix_back2fanfic(self, ctx, user: discord.Member = None):
        if not self._check_text_perms(ctx): return
        await self._send_response(ctx, self.get_fanfic_embed(), user)

    # ────────────────────────────────────────────────────────────────────────────────
    # Commands: Image Guidelines
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="image", description="Display image submission guidelines.")
    @app_commands.check(is_staff_or_guide)
    async def slash_image(self, interaction: Interaction, user: discord.Member = None):
        extra = "If you need image perms, please open a ticket in the <#1274120811434737726> channel!"
        await self._send_response(interaction, self.get_image_guidelines_embed(), user, content=extra)

    @commands.command(name="image")
    async def prefix_image(self, ctx, user: discord.Member = None):
        if not self._check_text_perms(ctx): return
        extra = "If you need image perms, please open a ticket in the <#1274120811434737726> channel!"
        await self._send_response(ctx, self.get_image_guidelines_embed(), user, content=extra)

    # ────────────────────────────────────────────────────────────────────────────────
    # Guild Guide Nominations
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="nomination_panel", description="Spawn the Guild Guide Nomination Panel (Owner Only).")
    @app_commands.check(lambda i: i.user.id == config.get("owner_id", 1125935493029310595))
    async def nomination_panel(self, interaction: Interaction):
        embed = discord.Embed(
            title="Guild Guide Nominations",
            description=(
                "Think someone would make a great **Guild Guide**?\n"
                "Click the button below to submit a nomination.\n"
                "You can only nominate **once**."
            ),
            color=discord.Color.gold()
        )
        view = NominationView(self.bot)
        await interaction.channel.send(embed=embed, view=view)
        await interaction.response.send_message("Panel sent.", ephemeral=True)

    @app_commands.command(name="reset_nominations", description="Reset the Guild Guide nominations database (Owner Only).")
    @app_commands.check(lambda i: i.user.id == config.get("owner_id", 1125935493029310595))
    async def reset_nominations(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            async with aiosqlite.connect("data/guild_nominations.db") as db:
                await db.execute("DELETE FROM nominations")
                await db.commit()
            await interaction.followup.send("✅ Nominations database has been reset.")
        except Exception as e:
            await interaction.followup.send(f"❌ Error resetting database: {e}")

class NominationView(View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Nominate a Guild Guide", style=ButtonStyle.primary, custom_id="nominate_guild_guide_btn")
    async def nominate_btn(self, interaction: Interaction, button: Button):
        # Check DB first
        async with aiosqlite.connect("data/guild_nominations.db") as db:
            async with db.execute("SELECT 1 FROM nominations WHERE nominator_id = ?", (interaction.user.id,)) as cursor:
                 if await cursor.fetchone():
                     await interaction.response.send_message("❌ You have already submitted a nomination!", ephemeral=True)
                     return

        await interaction.response.send_modal(NominationModal(self.bot))

class NominationModal(Modal):
    def __init__(self, bot):
        super().__init__(title="Nominate a Guild Guide", timeout=None)
        self.bot = bot
        self.nominee = TextInput(
            label="Who do you want to nominate?",
            placeholder="Type their name here...",
            style=discord.TextStyle.short,
            max_length=100
        )
        self.add_item(self.nominee)

    async def on_submit(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        
        # Double check DB to prevent race conditions
        async with aiosqlite.connect("data/guild_nominations.db") as db:
            async with db.execute("SELECT 1 FROM nominations WHERE nominator_id = ?", (interaction.user.id,)) as cursor:
                 if await cursor.fetchone():
                     await interaction.followup.send("❌ You have already submitted a nomination!", ephemeral=True)
                     return
            
            # Log to Thread
            thread_id = 1470178201765675073
            thread = self.bot.get_channel(thread_id)
            if thread:
                embed = discord.Embed(
                    title="New Guild Guide Nomination",
                    color=discord.Color.blue(),
                    timestamp=datetime.datetime.now(datetime.timezone.utc)
                )
                embed.add_field(name="Nominee", value=self.nominee.value, inline=False)
                embed.add_field(name="Nominated By", value=f"{interaction.user.mention} ({interaction.user.id})", inline=False)
                embed.set_footer(text=f"User ID: {interaction.user.id}")

                await thread.send(embed=embed)
            else:
                # Log error if thread not found?
                logging.error(f"Nomination log thread {thread_id} not found.")

            # Record in DB
            # Schema: id, guild_id, nominator_id
            await db.execute("INSERT OR IGNORE INTO nominations (guild_id, nominator_id) VALUES (?, ?)", (interaction.guild_id, interaction.user.id))
            await db.commit()

        await interaction.followup.send("✅ Thank you! Your nomination has been submitted.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(RulesCog(bot))