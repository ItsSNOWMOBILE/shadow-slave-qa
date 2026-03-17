import asyncio
import datetime
import json
import os
import re
import sys
import tempfile
import traceback
import warnings
from io import BytesIO

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from better_profanity import profanity
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

from core.config import config
from loader import load_extensions
import console

warnings.filterwarnings("ignore", category=DeprecationWarning)

# Intents setup
intents = discord.Intents.default()
intents.messages = True
intents.reactions = True
intents.guilds = True
intents.message_content = True
intents.members = True

maintenance_mode = False
profanity.load_censor_words()

def is_blocked_term(word: str) -> bool:
    """Block defining the word itself if it's profane."""
    return profanity.contains_profanity((word or "").strip())

def safe(text: str | None) -> str | None:
    """Censor any profanity in returned text."""
    if not text:
        return text
    return profanity.censor(text, censor_char="★")

# -------------------------
# Free Dictionary API
# -------------------------
async def fetch_dictionary(session: aiohttp.ClientSession, word: str):
    url = f"https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
    async with session.get(url, timeout=15) as resp:
        if resp.status != 200:
            raise RuntimeError("lookup failed")
        return await resp.json()

def parse_dictionary(payload, original_word: str):
    entry = payload[0]
    phonetics = [p["text"] for p in entry.get("phonetics", []) if p.get("text")]
    audio = next((p.get("audio") for p in entry.get("phonetics", []) if p.get("audio")), None)

    meanings = []
    for m in entry.get("meanings", []):
        if not m.get("definitions"):
            continue
        d0 = m["definitions"][0]
        meanings.append({
            "partOfSpeech": (m.get("partOfSpeech") or "definition").capitalize(),
            "definition": d0.get("definition", ""),
            "example": d0.get("example")
        })

    seen = set()
    synonyms = []
    for m in entry.get("meanings", []):
        for s in (m.get("synonyms") or []):
            if s not in seen:
                seen.add(s)
                synonyms.append(s)

    return {
        "word": entry.get("word", original_word),
        "phonetics": phonetics,
        "meanings": meanings,
        "synonyms": synonyms[:12],
        "audio": audio,
        "source_url": "https://dictionaryapi.dev/"
    }

async def get_definitions(word: str):
    if is_blocked_term(word):
        return {"blocked": True}

    async with aiohttp.ClientSession() as session:
        data = await fetch_dictionary(session, word)
        return parse_dictionary(data, word)

def apply_custom_mask(avatar, mask_image_path):
    mask = Image.open(mask_image_path).convert('L')
    mask = mask.resize(avatar.size, Image.LANCZOS)
    mask = ImageOps.invert(mask)
    avatar.putalpha(mask)
    return avatar

# -------------------------
# Bot Class with Setup Hook
# -------------------------
class SpellWeaveBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=["?", "T"], 
            intents=intents, 
            help_command=None
        )
    
    async def setup_hook(self):
        await load_extensions(self)

        try:
            await self.load_extension('jishaku')
            console.info("Jishaku loaded")
        except Exception:
            pass

    async def on_command_error(self, ctx, error):
        if isinstance(error, (commands.CommandNotFound, commands.MemberNotFound,
                               commands.UserNotFound, commands.BadArgument,
                               commands.MissingRequiredArgument)):
            return
        # Re-raise other errors so they appear in logs
        raise error

bot = SpellWeaveBot()

@bot.event
async def on_ready():
    await bot.change_presence(
        status=discord.Status.online,
        activity=discord.Activity(type=discord.ActivityType.watching, name="over the Dream Realm")
    )
    console.ready(
        name=str(bot.user),
        uid=bot.user.id,
        guilds=len(bot.guilds),
        cogs=len(bot.cogs),
    )

# Global check for maintenance mode
async def maintenance_check(interaction: discord.Interaction) -> bool:
    global maintenance_mode
    # Allows owner to bypass maintenance
    owner_id = config.get("owner_id", 1125935493029310595)
    if maintenance_mode and interaction.user.id != owner_id:
        await interaction.response.send_message(
            "The Spell is under maintenance. Please be patient while we work on getting it back up!", ephemeral=True
        )
        return False
    return True

# Apply global check to the command tree
bot.tree.interaction_check = maintenance_check

@bot.event
async def on_member_join(member):
    if member.guild.id != config.get("guild_id", 982182985862377522):
        return

    # Auto-role
    role_id = config.get("autorole_id", 982562609935052800)
    role = member.guild.get_role(role_id)
    if member.bot:
        return
    if role:
        try:
            await member.add_roles(role)
        except discord.HTTPException:
            pass
    
    # Verification Prompt
    verify_channel_id = config.get("verify_channel_id", 1298293087176757288)
    verify_channel = bot.get_channel(verify_channel_id)
    if verify_channel:
        verify_message = await verify_channel.send(f"{member.mention}, please verify yourself!")
        await asyncio.sleep(5)
        try:
            await verify_message.delete()
        except:
            pass

    # Welcome Image
    try:
        # Use local assets folder instead of hardcoded linux paths
        assets_dir = Path("assets")
        base_path = assets_dir / "base.png"
        mask_path = assets_dir / "border.png"
        font_path = assets_dir / "Roboto-Medium.ttf"

        if not base_path.exists() or not mask_path.exists():
            console.warn("Welcome image assets missing, skipping generation.")
            return

        banner = Image.open(base_path)
        
        # Discord.py 2.0 asset handling
        avatar_asset = member.display_avatar.with_size(128).with_format("png")
        avatar_bytes = await avatar_asset.read()
        avatar = Image.open(BytesIO(avatar_bytes))
        avatar = avatar.convert('RGBA') if avatar.mode != 'RGBA' else avatar

        avatar_size = (320, 320)
        avatar_position = (210, 165)
        avatar = avatar.resize(avatar_size, Image.LANCZOS)
        avatar_rounded = apply_custom_mask(avatar, str(mask_path))
        banner.paste(avatar_rounded, avatar_position, avatar_rounded)

        draw = ImageDraw.Draw(banner)
        font = ImageFont.truetype(str(font_path), size=80) 
        member_name = member.name
        member_name_position = (950, 350)
        draw.text(member_name_position, member_name, fill=(255, 255, 255), font=font)

        with tempfile.NamedTemporaryFile(delete=False, suffix='.png') as temp:
            banner.save(temp.name)
            channel_id = config.get("welcome_channel_id", 982237542483103746)
            channel = bot.get_channel(channel_id)
            if channel:
                await channel.send(f"[Welcome to the Dream Realm, {member.name}!]", file=discord.File(temp.name))
        
        os.remove(temp.name)
    except Exception as e:
        console.error(f"Welcome image failed: {e}")
        traceback.print_exc()

# -----------------------------
# Admin Commands (Sync etc)
# -----------------------------

@bot.command()
@commands.is_owner()
async def sync(ctx):
    """Syncs all commands as guild-only to this guild (instant update)."""
    console.info("Syncing commands to guild...")
    try:
        bot.tree.copy_global_to(guild=ctx.guild)
        synced = await bot.tree.sync(guild=ctx.guild)
        await ctx.send(f"Synced {len(synced)} commands to this guild.")
    except Exception as e:
        await ctx.send(f"Sync failed: {e}")

@bot.command()
@commands.is_owner()
async def clearguild(ctx):
    """Remove all guild-specific slash command duplicates from this guild (fixes doubles)."""
    try:
        await bot.http.bulk_upsert_guild_commands(bot.application_id, ctx.guild.id, [])
        await ctx.send("Guild-specific command overrides cleared. Global commands remain.")
    except Exception as e:
        await ctx.send(f"Failed: {e}")

@bot.command()
@commands.is_owner()
async def globalsync(ctx):
    """Syncs slash commands globally (takes up to 1 hour)."""
    try:
        synced = await bot.tree.sync()
        await ctx.send(f"Synced {len(synced)} commands globally.")
    except Exception as e:
        await ctx.send(f"Global sync failed: {e}")

@bot.command()
@commands.is_owner()
async def clearglobal(ctx):
    """Clear Discord's globally-registered slash commands (fixes duplicate commands).
    Does NOT touch the local command tree — run ?sync after to re-register guild-only."""
    try:
        await bot.http.bulk_upsert_global_commands(bot.application_id, [])
        await ctx.send("Global slash commands cleared from Discord. Run `?sync` to register as guild-only commands.")
    except Exception as e:
        await ctx.send(f"Failed: {e}")

# Slash command to toggle maintenance mode
@bot.tree.command(name="maintenance", description="Toggle maintenance mode")
@app_commands.check(lambda i: i.user.id == config.get("owner_id", 1125935493029310595)) 
async def toggle_maintenance(interaction: discord.Interaction):
    global maintenance_mode
    maintenance_mode = not maintenance_mode
    status = "enabled" if maintenance_mode else "disabled"
    await interaction.response.send_message(f"Maintenance mode {status}.", ephemeral=True)

# Command to define a word using a dictionary API
@bot.tree.command(name="define", description="Define a word (safe, pretty, no API key)")
@app_commands.describe(word="The English word to define")
async def define(interaction: discord.Interaction, word: str):
    await interaction.response.defer(ephemeral=False, thinking=True)

    try:
        data = await get_definitions(word.strip())
        if data.get("blocked"):
            return await interaction.followup.send(
                "⚠️ Sorry, I don’t provide definitions for that word.", ephemeral=True
            )

        phonetics = [safe(p) for p in data.get("phonetics", []) if p]
        synonyms  = [safe(s) for s in data.get("synonyms", []) if s]

        embed = discord.Embed(
            title=data["word"].capitalize(),
            description=f"*{' | '.join(phonetics) if phonetics else '—'}*",
            color=discord.Color.blurple()
        )
        embed.set_author(name="Dictionary")
        embed.set_thumbnail(url="https://cdn-icons-png.flaticon.com/512/3004/3004613.png")
        embed.set_footer(text="Safe definitions • Free Dictionary API • Profanity filtered")

        fields_added = 0
        for idx, m in enumerate(data.get("meanings", []), start=1):
            if fields_added >= 6:
                break
            definition = safe(m.get("definition") or "")
            example    = safe(m.get("example") or "")

            if not definition:
                continue

            value = f"> {definition}"
            if example:
                value += f"\n*{example}*"

            embed.add_field(
                name=f"{idx}. {m.get('partOfSpeech') or 'Definition'}",
                value=value[:1024],
                inline=False
            )
            fields_added += 1

        if synonyms:
            syn_line = ", ".join(synonyms)[:1024]
            embed.add_field(name="Synonyms", value=syn_line, inline=False)

        view = discord.ui.View()
        if data.get("audio"):
            view.add_item(discord.ui.Button(label="🔊 Pronunciation", url=data["audio"]))
        if data.get("source_url"):
            view.add_item(discord.ui.Button(label="Source", url=data["source_url"]))

        if len(embed.fields) == 0:
            return await interaction.followup.send(
                "I found results, but none were clean enough to display.", ephemeral=True
            )

        await interaction.followup.send(embed=embed, view=view)

    except Exception:
        await interaction.followup.send("Word not found or API error.", ephemeral=True)

# Run the bot with your token
if __name__ == "__main__":
    console.banner()
    if not os.path.exists("config.json"):
        console.error("config.json not found!")
    else:
        with open('config.json', 'r') as f:
            cfg = json.load(f)

        token = cfg.get("token")
        if token:
            bot.run(token)
        else:
            console.error("Token not found in config.json")