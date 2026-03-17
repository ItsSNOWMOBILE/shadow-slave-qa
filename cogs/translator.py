import asyncio
import discord
from discord.ext import commands, tasks
from discord import app_commands
import os
import aiohttp
from typing import Optional, Tuple, Iterable
from datetime import datetime, timedelta, timezone
import pytz
import re
import random
from deep_translator import GoogleTranslator
from helpers import get_role_id, BOT_OWNER_ID

# =======================
# ---- CONFIGURATION ----
# =======================
GUILD_ID = 982182985862377522

# SHADOW_SLAVE_NAMES = [
#     "Sunny", "Sunless", "Nephis", "Neph", "Cassie", "Cass", "Cassia", 
#     "Kai", "Effie", "Jet", "Mordret", "Mongrel", "Lord of Shadows",
#     "Caster", "Gunlaug", "Harper", "Arth", "Gemma", "Kido", "Tessai", 
#     "Jubei", "Seis", "Auro",
#     "Obel", "Luster", "Kim", "Belle", "Dorn", "Samara", "Quentin", 
#     "Winter", "Falcon Scott", "Aiko", "Beth", "Julius", "Gere", "Ray",
#     "Morgan", "Anvil", "Rain", "Ki Song", "Seishan", "Beastmaster", "Ravenheart", 
#     "Dirge", "Madoc", "Wake of Ruin", "Sky Tide", "Tyris", "Roan", "Naeve",
#     "Cormac", "Bloodwave", "Summer Knight", "White Feather", "Revel",
#     "Weaver", "Ariel", "Nether", "Hope", "Oblivion", "Eurys", "Solvane", "Noctis",
#     "Sevras", "Wind Flower", "Ananke", "Daeron", "Devouring Cloud",
#     "Saint", "Imp", "Nightmare", "Serpent", "Scavenger", "Fiend", "Mimic", "Slayer"
# ]
# SS_NAME_PATTERN = re.compile(
#     r'\b(' + '|'.join(re.escape(name) for name in SHADOW_SLAVE_NAMES) + r')\b', 
#     re.IGNORECASE
# )
# Role IDs
MOD_ROLE = 982992302651899934
MOD_ROLE_2 = 1312129330406752288
SENIOR_STAFF_ROLE = 1309609540299522048
BOT_SPECIALIST_ROLE = 1270097330934386791
TICKET_MASTER_ROLE = 1274135005886414848
TICKET_MASTER_TRIAL_ROLE = 1434690201455956009
ON_DUTY_ROLE = 1301644329231581235

# Channels
GALLERY_CHANNEL_ID = 982239318309474344   
IMAGE_RESULT_CHANNEL_ID = 1312626125536624640 

SIGHTENGINE_USER = os.getenv("SIGHTENGINE_USER", "").strip()
SIGHTENGINE_SECRET = os.getenv("SIGHTENGINE_SECRET", "").strip()

ONDUTY_TRIGGERS = {
    "by the authority of vigilance and duty, i command order upon the realm of queries—onduty, awaken!",
    "time to bring structure to the chaos—onduty, prepare for action!",
    "duty calls",
}

TIMEOUT_REGEX = re.compile(
    r"Majestic Spell, arbiter of hush, I submit myself to a silence of (?P<duration>.+?), acknowledging my unworthy deeds before your grace\.",
    re.IGNORECASE,
)

SNOW_TIMEOUT_REGEX = re.compile(
    r"SNO+W+\s+MUTE\s+ME\s+FOR\s+(?P<duration>.+?)(?:,?)\s+AND\s+MY\s+LIFE\s+(?:IS|WILL\s+BE)\s+YOURS",
    re.IGNORECASE,
)

IMAGE_EXTS = (".png", ".jpg", ".jpeg")
_DURATION_TOKEN = re.compile(
    r"(?P<val>\d+)\s*(?P<u>d|day|days|h|hr|hrs|hour|hours|m|min|mins|minute|minutes|s|sec|secs|second|seconds)",
    re.IGNORECASE,
)

def parse_time(s: str) -> int:
    total = 0
    for m in _DURATION_TOKEN.finditer(s.replace(",", " ")):
        val = int(m.group("val"))
        u = m.group("u").lower()
        if u.startswith("d"): total += val * 86400
        elif u.startswith("h"): total += val * 3600
        elif u.startswith("m"): total += val * 60
        elif u.startswith("s"): total += val
    return total

def _safe_mentions() -> discord.AllowedMentions:
    return discord.AllowedMentions(everyone=False, users=True, roles=False, replied_user=False)

def _has_any_role(member: discord.Member, role_ids: Iterable[int]) -> bool:
    member_role_ids = {r.id for r in member.roles}
    return any(rid in member_role_ids for rid in role_ids)

def _truncate(s: str, limit: int = 4096) -> str:
    return s if len(s) <= limit else (s[: limit - 1] + "…")

# =======================
# -------- COG ----------
# =======================

class Translation(commands.Cog):
    def __init__(self, _bot: commands.Bot):
        self._bot = _bot
        self._http: Optional[aiohttp.ClientSession] = None
    async def cog_load(self) -> None:
        self.translate_menu = app_commands.ContextMenu(
            name="Translate",
            callback=self.translate_ctx,
        )
        self.aicheck_menu = app_commands.ContextMenu(
            name="AI Check",
            callback=self.aicheck,
        )
        self._bot.tree.add_command(self.translate_menu)
        self._bot.tree.add_command(self.aicheck_menu)

    async def cog_unload(self) -> None:
        if self._http:
            await self._http.close()
            self._http = None
        # self.cure_time_check.cancel() # Was this here? Let's assume yes from context.
        self._bot.tree.remove_command(self.translate_menu.name, type=self.translate_menu.type)
        self._bot.tree.remove_command(self.aicheck_menu.name, type=self.aicheck_menu.type)

    # ========== Raw API Helper ==========
    
    async def _raw_edit_message(self, channel_id: int, message_id: int, payload: dict) -> Tuple[bool, str]:
        """
        Uses bot.http.request to send a raw PATCH request. 
        """
        from discord.http import Route
        
        r = Route('PATCH', '/channels/{channel_id}/messages/{message_id}', channel_id=channel_id, message_id=message_id)
        try:
            # Lazy load HTTP session if needed
            if self._http is None:
                self._http = aiohttp.ClientSession()

            # Discord.py v2 uses bot.http.request similar to nextcord but might differ slightly in internal API access
            # bot.http.request is not public API, but usually works.
            # In d.py 2.0, self._bot.http.request is correct.
            await self._bot.http.request(r, json=payload)
            return True, "200 OK"
        except Exception as e:
            return False, f"Error: {e}"

    # ========== Views ==========

    class TranslateView(discord.ui.View):
        def __init__(self, author: discord.Member, message: str):
            super().__init__(timeout=900)
            self.author = author
            self.message = message
            self.add_item(Translation.TranslateView.TranslateDropdown(self, author, message))

        class TranslateDropdown(discord.ui.Select):
            def __init__(self, parent, author: discord.Member, message: str):
                self.parent = parent
                self.author = author
                self.message = message
                languages = [
                    discord.SelectOption(label="en", description="English", emoji="🇺🇸"),
                    discord.SelectOption(label="zh", description="中国人", emoji="🇨🇳"),
                    discord.SelectOption(label="es", description="español", emoji="🇪🇸"),
                    discord.SelectOption(label="ja", description="Japanese", emoji="🇯🇵"),
                    discord.SelectOption(label="hi", description="Hindi", emoji="🇮🇳"),
                ]
                super().__init__(placeholder="Select Language", min_values=1, max_values=1, options=languages)

            async def callback(self, interaction: discord.Interaction):
                # assert self.view is not None # self.view is the View
                language = self.values[0].lower()
                await interaction.response.defer(ephemeral=True)
                try:
                    translated_message = await asyncio.to_thread(
                        GoogleTranslator(source="auto", target=language).translate,
                        self.message,
                    )
                    embed = discord.Embed(title="Translate", color=0x36393F, description=_truncate(translated_message))
                except Exception as e:
                    embed = discord.Embed(title="Translate", description="Action Failed...", color=0xFF0000)
                await interaction.edit_original_response(embed=embed)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None or message.guild.id != GUILD_ID:
            return

        m = TIMEOUT_REGEX.search(message.content)
        if not m:
            m = SNOW_TIMEOUT_REGEX.search(message.content)
            
        if m:
            await self._handle_self_timeout(message, m.group("duration"))
            return 
 

        if any(t in message.content.casefold() for t in ONDUTY_TRIGGERS):
            await self._toggle_on_duty(message)

        if message.channel.id == GALLERY_CHANNEL_ID and message.attachments:
            await self._analyze_attachments(message)

    @app_commands.command(name="translate", description="Translate text.")
    @app_commands.describe(message="Text to translate")
    async def translates(self, interaction: discord.Interaction, message: str):
        embed = discord.Embed(title="Translate", color=0x36393F, description=_truncate(message))
        await interaction.response.send_message(embed=embed, view=self.TranslateView(interaction.user, message), ephemeral=True)

    async def translate_ctx(self, interaction: discord.Interaction, message: discord.Message):
        embed = discord.Embed(title="Translate", color=0x36393F, description=_truncate(message.content or ""))
        await interaction.response.send_message(embed=embed, view=self.TranslateView(interaction.user, message.content or ""), ephemeral=True)

    async def aicheck(self, interaction: discord.Interaction, message: discord.Message):
        image_url: Optional[str] = None
        if message.attachments:
            for att in message.attachments:
                if (att.filename or "").lower().endswith(IMAGE_EXTS):
                    image_url = att.url
                    break
        if not image_url: return await interaction.response.send_message("No image found.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        score, err = await self._sightengine_check(image_url)
        embed = discord.Embed(title="Image Analysis Result", color=discord.Color.blue())
        if score is not None: embed.add_field(name="AI-Generated Probability", value=f"{score * 100:.2f}%", inline=False)
        if err: embed.add_field(name="Status", value=f"Error: {err}", inline=False)
        embed.set_image(url=image_url)
        await interaction.followup.send(embed=embed)

    # ========== Helpers ==========

    async def _handle_self_timeout(self, message: discord.Message, duration_str: str):
        secs = parse_time(duration_str)
        if secs < 3600: return await message.reply("Timeouts must be at least 1 hour.", allowed_mentions=_safe_mentions())
        until = datetime.now(timezone.utc) + timedelta(seconds=secs)
        try:
            await message.author.timeout(until)
        except (discord.Forbidden, discord.HTTPException):
            pass

        try:
            bot_msg = await message.channel.send(f"You've been timed out for **{duration_str}**.", allowed_mentions=_safe_mentions())
            await asyncio.sleep(10)
            await bot_msg.delete()
        except discord.HTTPException:
            pass

    async def _toggle_on_duty(self, message: discord.Message):
        # Determine On Duty Role ID with fallback
        on_duty_id = get_role_id("on_duty")
        if not on_duty_id:
            on_duty_id = ON_DUTY_ROLE
            
        on_duty_role = message.guild.get_role(on_duty_id)
        if not on_duty_role:
            return

        # Check Permissions: Admin or Owner bypass
        is_admin = message.author.guild_permissions.administrator
        is_owner = message.author.id == BOT_OWNER_ID

        # Staff Roles check
        staff_role_keys = ["mod", "mod2", "senior_staff", "specialist", "ticket_master", "ticketmaster_trial"]
        staff_role_ids = {get_role_id(k) for k in staff_role_keys}
        staff_role_ids.discard(0) # clean up failed lookups

        # Add any hardcoded fallback IDs if config fails?
        # Keeping existing ones as backup if get_role_id fails might be good, 
        # but the request is to fix it. Let's assume helpers works or we should just use the hardcoded ones as backup?
        # For now, let's trust get_role_id but add the old hardcoded ones into the set just in case config is empty 
        # (safety net, as user didn't ask to migrate to DB completely, just fix it).
        staff_role_ids.update({MOD_ROLE, MOD_ROLE_2, SENIOR_STAFF_ROLE, BOT_SPECIALIST_ROLE, TICKET_MASTER_ROLE, TICKET_MASTER_TRIAL_ROLE})

        has_staff_role = _has_any_role(message.author, staff_role_ids)

        if not (is_admin or is_owner or has_staff_role): 
            return

        try:
            if on_duty_role in message.author.roles:
                await message.author.remove_roles(on_duty_role, reason="On-duty toggle off")
                await message.reply("The watchful duty has ended...", allowed_mentions=_safe_mentions())
            else:
                await message.author.add_roles(on_duty_role, reason="On-duty toggle on")
                await message.reply("You're now on duty!", allowed_mentions=_safe_mentions())
        except Exception as e: 
            await message.reply(f"Permission error or failed to toggle: {e}", allowed_mentions=_safe_mentions())

    async def _sightengine_check(self, image_url: str) -> Tuple[Optional[float], Optional[str]]:
        if not SIGHTENGINE_USER or not SIGHTENGINE_SECRET: return None, "No credentials"
        if not self._http: self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20))
        params = {"url": image_url, "models": "genai", "api_user": SIGHTENGINE_USER, "api_secret": SIGHTENGINE_SECRET}
        try:
            async with self._http.get("https://api.sightengine.com/1.0/check.json", params=params) as resp:
                if resp.status != 200: return None, f"HTTP {resp.status}"
                data = await resp.json(content_type=None)
            score = float(data.get("type", {}).get("ai_generated"))
            return score, None
        except Exception as e: return None, f"{type(e).__name__}: {e}"

    async def _analyze_attachments(self, message: discord.Message):
        dest = message.guild.get_channel(IMAGE_RESULT_CHANNEL_ID) or self._bot.get_channel(IMAGE_RESULT_CHANNEL_ID)
        if not dest: return
        for att in message.attachments:
            if not (att.filename or "").lower().endswith(IMAGE_EXTS): continue
            score, err = await self._sightengine_check(att.url)
            embed = discord.Embed(title="Image Analysis Result", color=discord.Color.blue())
            if score is not None: embed.add_field(name="AI-Generated Probability", value=f"{score * 100:.2f}%", inline=False)
            if err: embed.add_field(name="Status", value=f"Error: {err}", inline=False)
            embed.set_image(url=att.url)
            embed.set_footer(text=f"Requested by {message.author}", icon_url=getattr(message.author.display_avatar, "url", discord.Embed.Empty))
            try:
                await dest.send(embed=embed)
            except discord.HTTPException:
                pass

async def setup(bot):
    await bot.add_cog(Translation(bot))