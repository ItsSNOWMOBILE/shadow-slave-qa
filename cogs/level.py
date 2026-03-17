import time
import io
import aiosqlite
import discord
import os
import requests
import tempfile
import datetime
from typing import Dict, Any, List, Optional
from discord import app_commands, Interaction
from discord.ext import commands
from helpers import generate_card, is_specialist, create_level_image
from cogs.game.minigames.runedecipher import RuneDecipherGame

TESTING_GUILD_ID = 982182985862377522

ROLE_THRESHOLDS = [
    (3, 1153466567011602472),
    (11, 1003740980610089050),
    (22, 1003741542424526998),
    (33, 1003742026761785436),
    (44, 1003742283960692827),
    (55, 1003742712467574846),
    (66, 1003742973516853252),
    (77, 1003743224076185692)
]

# Daemon Badges Order (Youngest to Eldest)
# Format: PrestigeLevel: ("Name", RoleID)
BADGES = {
    1: ("Nether", 1461011001989402644),
    2: ("Rime", 1461011025171054781),
    3: ("Mirage", 1461011022922911785),
    4: ("Ariel", 1461011020033036552),
    5: ("Oblivion", 1461011016845496371),
    6: ("Hope", 1461011009941672101),
    7: ("Weaver", 1461010889808416904)
}

def xp_for_level(level: int) -> int:
    """Calculate the total XP required to reach a given level."""
    return 140 * (level ** 2) - 100 * level

def create_nightmare_embed(
    user: discord.User,
    result: str,                # "win" or "loss"
    prestige: int,
    next_prestige: int,
    level_start: int = None,    # Legacy bonus starting level
    badge_name: str = None,
    role_msg: str = "",
    attempts_left: int = None
) -> discord.Embed:
    
    if result.lower() == "win":
        color = 0xFFD700  # Gold
        title = "🔥 NIGHTMARE CONQUERED! 🔥"
        description = f"**{user.display_name}** has survived the **{badge_name or f'Nightmare {next_prestige}'}**!"
        description += f"{role_msg}"
    else:
        color = 0x8B0000  # Dark Red
        title = "💀 NIGHTMARE FAILED 💀"
        description = (
            f"The runes remain indecipherable, and **{user.display_name}'s** mind fractures.\n"
            "You may attempt again in 12 hours."
        )
    
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow()
    )
    
    # Prestige / Ascension Field
    if result.lower() == "win":
        embed.add_field(
            name="⚔️ Ascension",
            value=f"Prestige: **{prestige}** ➔ **{next_prestige}**",
            inline=True
        )
        if level_start is not None and level_start > 1:
            embed.add_field(
                name="🛡 Legacy Bonus",
                value=f"Started at **Level {level_start}**",
                inline=True
            )
        embed.add_field(
            name="✨ Buffs",
            value="• +10% XP gain\n• -1s message cooldown",
            inline=True
        )
    else:
        # Add attempts remaining if available
        if attempts_left is not None:
            embed.add_field(
                name="Attempts Remaining",
                value=f"**{attempts_left}**",
                inline=True
            )
    
    # Footer with dynamic flavor text
    if result.lower() == "win":
        embed.set_footer(
            text="The shadows bend before your will...",
            icon_url=user.display_avatar.url
        )
    else:
        embed.set_footer(
            text="The nightmare lingers. Will you rise again?",
            icon_url=user.display_avatar.url
        )
    
    return embed

class RankXP(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db_path = "data/maki.db"

    async def cog_load(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute('''
                CREATE TABLE IF NOT EXISTS xp_data (
                    user_id INTEGER PRIMARY KEY,
                    xp INTEGER NOT NULL DEFAULT 0,
                    level INTEGER NOT NULL DEFAULT 0,
                    last_message_time REAL NOT NULL DEFAULT 0,
                    prestige INTEGER DEFAULT 0,
                    active_badge TEXT DEFAULT NULL,
                    last_nightmare_attempt TEXT DEFAULT NULL,
                    legacy_max_level INTEGER DEFAULT 0
                );
            ''')
            # New Table for Active Games
            await db.execute('''
                CREATE TABLE IF NOT EXISTS nightmare_games (
                    user_id INTEGER PRIMARY KEY,
                    channel_id INTEGER,
                    message_id INTEGER,
                    start_time REAL,
                    state_data TEXT
                );
            ''')

            # Schema Migrations (Safety)
            try:
                await db.execute("ALTER TABLE xp_data ADD COLUMN prestige INTEGER DEFAULT 0")
            except: pass
            try:
                await db.execute("ALTER TABLE xp_data ADD COLUMN active_badge TEXT DEFAULT NULL")
            except: pass
            try:
                await db.execute("ALTER TABLE xp_data ADD COLUMN last_nightmare_attempt TEXT DEFAULT NULL")
            except: pass
            try:
                 await db.execute("ALTER TABLE xp_data ADD COLUMN legacy_max_level INTEGER DEFAULT 0")
            except: pass
            
            # Ensure nightmare_games has 'finished' column
            try:
                await db.execute("ALTER TABLE nightmare_games ADD COLUMN finished INTEGER DEFAULT 0")
            except: pass
            
            await db.commit()
            
        # Restore active games
        self.bot.loop.create_task(self.restore_games())

    async def restore_games(self):
        await self.bot.wait_until_ready()
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT user_id, message_id, state_data FROM nightmare_games WHERE finished = 0") as cursor:
                rows = await cursor.fetchall()
                
        for row in rows:
            user_id, msg_id, state_json = row
            try:
                import json
                state = json.loads(state_json)
                
                # Determine Mode callbacks
                mode = state.get("mode", "Ranked")
                if mode == "Practice":
                     cb_win = self.on_training_win
                     cb_loss = self.on_training_loss
                else:
                     cb_win = self._handle_win
                     cb_loss = self._handle_loss
                
                # Reconstruct View
                from .game.minigames.runedecipher import RuneDecipherGame
                view = RuneDecipherGame(user_id, cb_win, cb_loss, self.db_path, mode=mode)
                view.load_state(state)
                view.message_id = msg_id 
                
                if msg_id:
                     self.bot.add_view(view, message_id=msg_id)
            except Exception as e:
                print(f"Failed to restore game for user {user_id}: {e}")

    # Callbacks for the view (So view doesn't need to know about Level logic inner details)
    async def on_nightmare_win(self, interaction: Interaction, result_data: dict = None):
         # We need to run the specific win logic (XP reset, etc). 
         # Since this logic relies on local vars in the command, we need to refactor it to be a method on the Cog.
         await self._handle_win(interaction)

    async def on_nightmare_loss(self, interaction: Interaction, secret_code: list):
         await self._handle_loss(interaction)

    # Centralized Handlers
    async def _handle_win(self, inter: Interaction):
        user_id = inter.user.id
        
        async with aiosqlite.connect(self.db_path) as db:
            # Mark Game as Finished FIRST
            await db.execute("UPDATE nightmare_games SET finished = 1 WHERE user_id = ?", (user_id,))
            
            # Fetch current stats
            async with db.execute("SELECT level, prestige, xp, legacy_max_level FROM xp_data WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
            
            if not row: return 
            level, prestige, current_xp, legacy_max_val = row[0], (row[1] or 0), row[2], (row[3] or 0)
            
            # 1. Calculate Rewards (Prestige Logic)
            next_prestige = prestige + 1
            badge_name = f"Nightmare {next_prestige}"
            badge_role_id = None
            if next_prestige in BADGES:
                 badge_name = BADGES[next_prestige][0]
                 badge_role_id = BADGES[next_prestige][1]

            new_legacy_max = max(legacy_max_val, level)
            xp_at_77 = 140 * (77 ** 2) - 100 * 77
            
            if current_xp > xp_at_77:
                excess_xp = current_xp - xp_at_77
                start_xp = int(excess_xp * 0.10)
            else:
                start_xp = 0

            new_level = 0
            while start_xp >= (140 * ((new_level + 1) ** 2) - 100 * (new_level + 1)):
                new_level += 1
            new_level = max(1, new_level)
            
            now_iso = datetime.datetime.now().isoformat()
            
            await db.execute("""
                UPDATE xp_data 
                SET level = ?, xp = ?, prestige = prestige + 1, legacy_max_level = ?, last_nightmare_attempt = ?
                WHERE user_id = ?
            """, (new_level, start_xp, new_legacy_max, now_iso, user_id))
            await db.commit()



        # Update Level Roles (Reset logic)
        if inter.guild and isinstance(inter.user, discord.Member):
            await self.update_level_role(inter.user, new_level)

        # Role Assign (Badge)
        role_msg = ""
        if badge_role_id and inter.guild:
            role = inter.guild.get_role(badge_role_id)
            if role:
                try:
                     await inter.user.add_roles(role, reason="Nightmare Conquered")
                     role_msg = f"\n**Role Granted:** {role.mention}"
                except:
                     role_msg = "\n(Failed to assign role)"

        embed = discord.Embed(title="Nightmare Conquered!", color=0xFFD700)
        embed.description = f"**{inter.user.name}** has survived the **{badge_name}**!{role_msg}"
        embed.add_field(name="Ascension", value=f"Prestige **{prestige}** ➔ **{next_prestige}**")
        embed.add_field(name="Bonus", value=f"Started at **Level {new_level}** (Legacy Bonus)")
        embed.add_field(name="Buffs", value="**+10% XP**\n**-1s Cooldown**")

        if not inter.response.is_done():
             await inter.response.send_message(embed=embed)
        else:
             await inter.followup.send(embed=embed)

    async def _handle_loss(self, inter: Interaction, secret_code: list = None):
        user_id = inter.user.id
        now_iso = datetime.datetime.now().isoformat()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE nightmare_games SET finished = 1 WHERE user_id = ?", (user_id,))
            await db.execute("UPDATE xp_data SET last_nightmare_attempt = ? WHERE user_id = ?", (now_iso, user_id))
            await db.commit()
        
        desc = "The runes remain indecipherable... Your mind fractures."
        if secret_code:
             code_str = " ".join([str(x) for x in secret_code])
             desc += f"\nThe code was: `{code_str}`"
             
        embed = discord.Embed(title="Nightmare Failed", description=desc, color=0x992d22)
        embed.set_footer(text="You may attempt again in 12 hours.")
        
        if not inter.response.is_done():
             await inter.response.send_message(embed=embed)
        else:
             await inter.followup.send(embed=embed)
             
    @commands.Cog.listener()
    async def on_guild_join(self, guild):
        pass # Placeholder



    async def get_allowed_channels(self):
        """Retrieves allowed channel and category IDs from the database."""
        allowed_channels = set()
        allowed_categories = set()
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT id, type FROM allowed_channels") as cursor:
                rows = await cursor.fetchall()
                for row in rows:
                    if row[1] == "channel":
                        allowed_channels.add(row[0])
                    elif row[1] == "category":
                        allowed_categories.add(row[0])
        return allowed_channels, allowed_categories

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        allowed_channels, allowed_categories = await self.get_allowed_channels()
        if allowed_channels or allowed_categories:
            if not message.guild or (message.channel.id not in allowed_channels and 
            (not hasattr(message.channel, "category") or not message.channel.category or message.channel.category.id not in allowed_categories)):
                return

        now = time.time()

        async with aiosqlite.connect(self.db_path) as db:
            # Fetch user data including new prestige column
            async with db.execute(
                "SELECT xp, level, last_message_time, prestige FROM xp_data WHERE user_id = ?",
                (message.author.id,)
            ) as cursor:
                row = await cursor.fetchone()

            if row is None:
                xp, level, last_time, prestige = (0, 0, 0, 0)
            else:
                xp, level, last_time, prestige = row[0], row[1], row[2], (row[3] or 0)

            # --- Prestige Benefits ---
            # 1. Reduced Cooldown: -1s per Prestige, min 5s
            cooldown_reduction = min(10, prestige) # Cap reduction at 10s (so 15-10=5s min)
            cooldown = max(5, 15 - cooldown_reduction)
            
            if now - last_time < cooldown:
                return

            # 2. XP Buff: +10% per Prestige
            base_xp_gain = 20
            xp_multiplier = 1 + (0.1 * prestige)
            xp_gain = int(base_xp_gain * xp_multiplier)
            
            xp += xp_gain
            leveled_up = False

            # Check if the user qualifies for a level-up.
            while xp >= xp_for_level(level + 1):
                level += 1
                leveled_up = True

            # Insert or update the user's data.
            await db.execute("""
                INSERT INTO xp_data (user_id, xp, level, last_message_time, prestige) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET 
                    xp = excluded.xp, 
                    level = excluded.level, 
                    last_message_time = excluded.last_message_time
            """, (message.author.id, xp, level, now, prestige))
            await db.commit()

        if leveled_up:
            await self.process_level_up(message, level)

    async def process_level_up(self, message, level):
        # Fetch the level-up channel.
        levelup_channel = self.bot.get_channel(1003745580083847261)
        if levelup_channel is None:
            try:
                levelup_channel = await self.bot.fetch_channel(1003745580083847261)
            except Exception as e:
                print(f"Error fetching level-up channel: {e}")
                return

        avatar_url = str(message.author.display_avatar.url)
        # Determine the role color.
        colored_roles = [role for role in message.author.roles if role.color.value]
        if colored_roles:
            highest_colored_role = max(colored_roles, key=lambda r: r.position)
            role_color = (highest_colored_role.color.r, highest_colored_role.color.g,
                        highest_colored_role.color.b, 255)
        else:
            role_color = (0, 255, 160, 255)  # Default teal.

        try:
            # Note: create_level_image is likely synchronous (PIL)
            img_buffer = create_level_image(avatar_url, level, role_color)
        except Exception as e:
            print("Error generating level-up image:", e)
            return

        file = discord.File(img_buffer, filename="level_card.png")
        await levelup_channel.send(
            f"**[{message.author.mention}, your shadow grows stronger!]**",
            file=file
        )

        # --- Role Assignment ---
        if message.guild:
             await self.update_level_role(message.author, level)

    async def update_level_role(self, member: discord.Member, level: int):
        """Updates the user's role based on their level."""
        guild = member.guild
        if not guild: return

        correct_role_id = None
        for threshold, role_id in reversed(ROLE_THRESHOLDS):
            if level >= threshold:
                correct_role_id = role_id
                break

        if correct_role_id is not None:
            correct_role = guild.get_role(correct_role_id)
            if correct_role:
                roles_to_remove = []
                for t, role_id in ROLE_THRESHOLDS:
                    role = guild.get_role(role_id)
                    if role and role in member.roles and role.id != correct_role_id:
                        roles_to_remove.append(role)
                if roles_to_remove:
                    try:
                        await member.remove_roles(*roles_to_remove, reason="Updating level role")
                    except Exception as e:
                        print(f"Error removing old roles: {e}")

                if correct_role not in member.roles:
                    try:
                        await member.add_roles(correct_role, reason="Assigning new level role")
                    except Exception as e:
                        print(f"Error adding correct role: {e}")

    @app_commands.command(name="rank", description="Show your rank card.")
    @app_commands.describe(member="Member to view")
    async def rank(self, interaction: Interaction, member: discord.Member = None):
        if not member: member = interaction.user
        await interaction.response.defer()
        
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT xp, level, prestige, active_badge FROM xp_data WHERE user_id = ?", (member.id,)) as cursor:
                row = await cursor.fetchone()
            
            if row is None:
                total_xp, level, prestige, active_badge = 0, 0, 0, None
            else:
                total_xp, level, prestige, active_badge = row[0], row[1], (row[2] or 0), row[3]

            async with db.execute(
                "SELECT COUNT(*) FROM xp_data WHERE level > ? OR (level = ? AND xp > ?)",
                (level, level, total_xp)
            ) as cursor:
                res = await cursor.fetchone()
            rank_pos = res[0] + 1
            
        xp_current = total_xp - xp_for_level(level)
        xp_needed = xp_for_level(level + 1) - xp_for_level(level)
        
        # Determine Rank Title / Badge
        rank_display = f"#{rank_pos}"
        if active_badge == "HIDDEN":
            pass # Keep as Rank #
        elif active_badge:
            rank_display = f"{active_badge}"
        elif prestige > 0:
            # Default to highest unlocked title if no active badge set
            # 1=Nether, ..., 7=Weaver
            # Cap at 7
            p_cap = min(7, prestige)
            if p_cap in BADGES:
                 rank_display = BADGES[p_cap][0]
            else:
                 rank_display = f"Nightmare {prestige}"

        # Image Generation
        try:
            avatar_url = member.display_avatar.url
            response = requests.get(avatar_url)
            response.raise_for_status()
            
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                tmp.write(response.content)
                avatar_path = tmp.name
        except Exception as e:
            avatar_path = "default_avatar.png"
            
        try:
            card_image = generate_card(
                username=member.name,
                rank=rank_display,
                level=str(level),
                experience=xp_current,
                max_experience=xp_needed,
                avatar_path=avatar_path,
                background_path="background.jpg",
                prestige=prestige  # Pass prestige for visual flair (stars etc)
            )

            buffer = io.BytesIO()
            card_image.save(buffer, format="PNG")
            buffer.seek(0)
            
            file = discord.File(fp=buffer, filename="rank_card.png")
            await interaction.followup.send(file=file)
            
            try:
                if os.path.exists(avatar_path) and "default_avatar" not in avatar_path:
                    os.remove(avatar_path)
            except: pass
            
        except Exception as e:
            await interaction.followup.send(f"Failed to generate rank card: {e}")

    # XP Management Group
    xp_group = app_commands.Group(name="xp", description="Manage XP and Leveling.")

    @xp_group.command(name="allowed", description="Sets the allowed channels and categories for XP awards.")
    @app_commands.check(is_specialist)
    @app_commands.describe(channels="Channels to allow", categories="Categories to allow")
    async def set_allowed(
        self, 
        interaction: Interaction, 
        channels: discord.TextChannel = None,
        categories: discord.CategoryChannel = None
    ):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM allowed_channels")
            
            if channels:
                await db.execute(
                    "INSERT INTO allowed_channels (id, type) VALUES (?, ?)", 
                    (channels.id, "channel")
                )
            
            if categories:
                await db.execute(
                    "INSERT INTO allowed_channels (id, type) VALUES (?, ?)", 
                    (categories.id, "category")
                )
            
            await db.commit()
        await interaction.response.send_message("Allowed channels and categories have been updated.")

    @xp_group.command(name="modify", description="Modify a user's XP by a specified amount.")
    @app_commands.check(is_specialist)
    @app_commands.describe(member="Target member", xp_delta="Amount to change XP by")
    async def modify_xp(
        self, 
        interaction: Interaction, 
        member: discord.Member, 
        xp_delta: int
    ):
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT xp, level FROM xp_data WHERE user_id = ?", (member.id,)) as cursor:
                row = await cursor.fetchone()
            
            if row is None:
                current_xp, current_level = 0, 0
            else:
                current_xp, current_level = row

            new_xp = max(current_xp + xp_delta, 0)
            
            new_level = 0
            while new_xp >= xp_for_level(new_level + 1):
                new_level += 1

            now = time.time()
            # Upsert
            await db.execute("""
                INSERT INTO xp_data (user_id, xp, level, last_message_time) VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET xp = excluded.xp, level = excluded.level
            """, (member.id, new_xp, new_level, now))
            await db.commit()

        # Update Role
        await self.update_level_role(member, new_level)

        await interaction.response.send_message(
            f"Modified XP for **{member.name}** by **{xp_delta}**.\nNew XP: **{new_xp}** | New Level: **{new_level}**"
        )

    # Level Management Group
    level_group = app_commands.Group(name="level", description="Manage levels")

    @level_group.command(name="set", description="Modify a user's level directly.")
    @app_commands.check(is_specialist)
    @app_commands.describe(member="Target member", new_level="New level")
    async def modify_level(
        self,
        interaction: Interaction,
        member: discord.Member,
        new_level: int
    ):
        if new_level < 0:
            await interaction.response.send_message("Level cannot be negative.", ephemeral=True)
            return

        new_xp = xp_for_level(new_level)
        now = time.time()
        
        async with aiosqlite.connect(self.db_path) as db:
            # Upsert
            await db.execute("""
                INSERT INTO xp_data (user_id, xp, level, last_message_time) VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET xp = excluded.xp, level = excluded.level
            """, (member.id, new_xp, new_level, now))
            await db.commit()

        # Update Role
        await self.update_level_role(member, new_level)

        await interaction.response.send_message(
            f"Modified level for **{member.name}** to **{new_level}**. XP has been set to **{new_xp}**."
        )

    # ────────────────────────────────────────────────────────────────────────────────
    # Prestige System: Nightmare Challenges
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="settings", description="Configure your Rank Card (Badges).")
    async def settings(self, interaction: Interaction):
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT prestige, active_badge FROM xp_data WHERE user_id = ?", (interaction.user.id,)) as cursor:
                row = await cursor.fetchone()
        
        if not row:
            return await interaction.response.send_message("You have no profile yet.", ephemeral=True)
            
        prestige, active_badge = (row[0] or 0), row[1]
        if prestige < 1:
            return await interaction.response.send_message("You must conquer a Nightmare first to unlock badges.", ephemeral=True)

        # Generate Select Options based on Prestige
        options = []
        # Option to Hide Badge
        options.append(discord.SelectOption(label="Hide Badge", description="Show rank position instead", value="HIDDEN", emoji="🚫"))
        
        for p_lvl in range(1, prestige + 1):
            if p_lvl in BADGES:
                badge_info = BADGES[p_lvl]
                badge_name = badge_info[0]
                options.append(discord.SelectOption(label=f"{badge_name} (Tier {p_lvl})", value=badge_name, default=(badge_name == active_badge)))
        
        if not options:
            return await interaction.response.send_message("No specific Daemon Badges unlocked yet.", ephemeral=True)

        view = discord.ui.View()
        select = discord.ui.Select(placeholder="Equip a Badge...", options=options[:25]) # 25 max options

        async def callback(inter: Interaction):
            val = select.values[0]
            await inter.response.defer(ephemeral=True) # Defer as role updates can take time
            
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("UPDATE xp_data SET active_badge = ? WHERE user_id = ?", (val, inter.user.id))
                await db.commit()
            
            # Role Sync Logic
            if inter.guild:
                # 1. Identify all Daemon Roles
                all_badge_role_ids = [info[1] for info in BADGES.values()]
                roles_to_remove = []
                role_to_add = None
                
                # 2. Determine which to add and which to remove
                selected_role_id = None
                if val != "HIDDEN":
                    # Find role ID for selected badge name
                    for info in BADGES.values():
                        if info[0] == val:
                            selected_role_id = info[1]
                            break
                
                for r_id in all_badge_role_ids:
                    role = inter.guild.get_role(r_id)
                    if role:
                        if r_id == selected_role_id:
                            role_to_add = role
                        elif role in inter.user.roles:
                            roles_to_remove.append(role)
                
                # 3. Apply Changes
                try:
                    if roles_to_remove:
                        await inter.user.remove_roles(*roles_to_remove, reason="Swapping Badge")
                    if role_to_add and role_to_add not in inter.user.roles:
                        await inter.user.add_roles(role_to_add, reason="Equipping Badge")
                except Exception as e:
                    return await inter.followup.send(f"Settings saved, but failed to update roles: {e}", ephemeral=True)

            msg = f"Equipped badge: **{val}**"
            if val == "HIDDEN":
                msg = "Badge hidden. Daemon Role removed."
            else:
                 msg += "\nDaemon Role updated."
            
            await inter.edit_original_response(content=msg, view=None)

        select.callback = callback
        view.add_item(select)
        await interaction.response.send_message("Select a Daemon Badge to display on your Rank Card:", view=view, ephemeral=True)




    nightmare_group = app_commands.Group(name="nightmare", description="Nightmare Challenges (Prestige)")
    
    @nightmare_group.command(name="challenge", description="Attempt to conquer a Nightmare and Ascend.")
    async def nightmare_challenge(self, interaction: Interaction):
        user_id = interaction.user.id
        
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT level, prestige, last_nightmare_attempt, xp, legacy_max_level FROM xp_data WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
        
        if not row:
            return await interaction.response.send_message("You are not ready.", ephemeral=True)
            
        level, prestige, last_attempt, current_xp, legacy_max_val = row[0], (row[1] or 0), row[2], row[3], (row[4] or 0)
        
        # 1. Level Check (77)
        if level < 77:
            return await interaction.response.send_message(f"You must be at least **Level 77** to challenge a Nightmare. (Current: {level})", ephemeral=True)
            
        # 2. Cooldown Check
        if last_attempt:
            try:
                last_try_dt = datetime.datetime.fromisoformat(last_attempt)
                diff = datetime.datetime.now() - last_try_dt
                if diff.total_seconds() < 43200: # 12 hours
                    hours_left = int((43200 - diff.total_seconds()) // 3600)
                    return await interaction.response.send_message(f"You are still recovering from your last nightmare. Try again in {hours_left} hours.", ephemeral=False)
            except ValueError:
                pass # Parse error, ignore

        # 2b. Active Game Check
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT state_data, message_id FROM nightmare_games WHERE user_id = ? AND finished = 0", (interaction.user.id,)) as cursor:
                 active_game_row = await cursor.fetchone()
        
        game = None
        if active_game_row:
             import json
             try:
                 state = json.loads(active_game_row[0])
                 
                 if state.get("mode") == "Practice":
                     game = None
                 else:
                     message_id = active_game_row[1]
                     from .game.minigames.runedecipher import RuneDecipherGame
                     game = RuneDecipherGame(interaction.user.id, self._handle_win, self._handle_loss, self.db_path)
                     game.load_state(state)
                     
                     try:
                         game.message = await interaction.channel.fetch_message(message_id) 
                     except: pass 
                     
                     await interaction.response.send_message("<:weaver_eye:1459400691654066206> **The Nightmare persists...** Resuming your challenge.", ephemeral=False)
             except Exception as e:
                 await interaction.response.send_message(f"Error resuming nightmare: {e}. Starting new.", ephemeral=False)
                 game = None
                 
        if not game:
             # 3. Start New Game
             next_prestige = prestige + 1
             from .game.minigames.runedecipher import RuneDecipherGame
             game = RuneDecipherGame(interaction.user.id, self._handle_win, self._handle_loss, self.db_path)
             
             # Init DB Entry
             import json
             initial_state = {
                "secret": game.secret,
                "pool": game.pool,
                "attempts": game.attempts,
                "history": [],
                "eliminated": [],
                "current_guess": [],
                "finished": False,
                "rune_colors": game.rune_colors
            }
             async with aiosqlite.connect(self.db_path) as db:
                await db.execute("""
                    INSERT INTO nightmare_games (user_id, start_time, state_data, finished, message_id)
                    VALUES (?, ?, ?, 0, NULL)
                    ON CONFLICT(user_id) DO UPDATE SET 
                        start_time = excluded.start_time,
                        state_data = excluded.state_data,
                        finished = 0,
                        message_id = NULL
                """, (interaction.user.id, datetime.datetime.now().isoformat(), json.dumps(initial_state)))
                await db.commit()

             if interaction.response.is_done():
                 await interaction.followup.send(f"<:weaver_eye:1459400691654066206> **Nightmare Initiated** (Prestige {prestige} -> {next_prestige}).\n*Decipher the extensive rune sequence...*", ephemeral=False)
             else:
                 await interaction.response.send_message(f"<:weaver_eye:1459400691654066206> **Nightmare Initiated** (Prestige {prestige} -> {next_prestige}).\n*Decipher the extensive rune sequence...*", ephemeral=False)

        msg = await interaction.original_response()
        game.message = msg
        game.message_id = msg.id
        
        # SAVE MESSAGE ID FOR PERSISTENCE
        async with aiosqlite.connect(self.db_path) as db:
             await db.execute("UPDATE nightmare_games SET message_id = ? WHERE user_id = ?", (msg.id, interaction.user.id))
             await db.commit()
             
        # Content MUST be cleared for Components V2
        await msg.edit(content=None, embed=None, view=game)
        
        async def on_win(inter: Interaction):
            # Calculate Rewards
            
            # --- Legacy Level Bonus (10% XP Carryover) ---
            # preserve max level
            new_legacy_max = max(legacy_max_val, level)
            
            xp_at_77 = xp_for_level(77)
            
            # Calculate 10% of Excess XP
            if current_xp > xp_at_77:
                excess_xp = current_xp - xp_at_77
                start_xp = int(excess_xp * 0.10)
            else:
                start_xp = 0

            # Determine Level from Start XP
            new_level = 0
            while start_xp >= xp_for_level(new_level + 1):
                new_level += 1
            
            # Minimum Level 1
            new_level = max(1, new_level)
            
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("""
                    UPDATE xp_data 
                    SET level = ?, xp = ?, prestige = prestige + 1, legacy_max_level = ?
                    WHERE user_id = ?
                """, (new_level, start_xp, new_legacy_max, user_id))
                await db.commit()
            
            # Assign Role if configured
            role_msg = ""
            if badge_role_id and inter.guild:
                role = inter.guild.get_role(badge_role_id)
                if role:
                    try:
                         await inter.user.add_roles(role, reason="Nightmare Conquered")
                         role_msg = f"\n**Role Granted:** {role.mention}"
                    except:
                         role_msg = "\n(Failed to assign role - check bot permissions)"

            # Embed
            embed = create_nightmare_embed(
                user=inter.user,
                result="win",
                prestige=prestige,
                next_prestige=next_prestige,
                level_start=new_level,
                badge_name=badge_name,
                role_msg=role_msg
            )

            if inter.response.is_done():
                 await inter.followup.send(embed=embed)
            else:
                 await inter.response.send_message(embed=embed)

        async def on_loss(inter: Interaction, param):
            # Set cooldown
            now_iso = datetime.datetime.now().isoformat()
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("UPDATE xp_data SET last_nightmare_attempt = ? WHERE user_id = ?", (now_iso, user_id))
                await db.commit()
            
            # Param is 'secret' here usually, but we need attempts left really.
            # We can access game.attempts from closure scope if game is defined, but game might be recreated.
            # Safe assumption: 0 attempts left on loss usually.
            
            embed = create_nightmare_embed(
                user=inter.user,
                result="loss",
                prestige=prestige,
                next_prestige=next_prestige,
                attempts_left=0 
            )
            
            if inter.response.is_done():
                 await inter.followup.send(embed=embed)
            else:
                 await inter.response.send_message(embed=embed)

    @nightmare_group.command(name="training", description="Practice the Rune Decipher without risk or reward.")
    async def nightmare_training(self, interaction: Interaction):
        user_id = interaction.user.id
        
        # 0. Fetch Level
        async with aiosqlite.connect(self.db_path) as db:
             async with db.execute("SELECT level FROM xp_data WHERE user_id = ?", (user_id,)) as cursor:
                 row = await cursor.fetchone()
        level = row[0] if row else 0
        
        # 1. Active Game Check (Blocking if Ranked)
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT state_data, message_id FROM nightmare_games WHERE user_id = ? AND finished = 0", (user_id,)) as cursor:
                 active_game_row = await cursor.fetchone()
        
        game = None
        if active_game_row:
             import json
             try:
                 state = json.loads(active_game_row[0])
                 mode = state.get("mode", "Ranked")
                 message_id = active_game_row[1]
                 
                 if mode == "Ranked":
                     if level < 77:
                          # Allow Overwrite (Zombie Game)
                          pass
                     else:
                          return await interaction.response.send_message("❌ You are currently in a real **Nightmare**. You cannot escape to training now.", ephemeral=True)
                 else:
                     # Resume Practice
                     from .game.minigames.runedecipher import RuneDecipherGame
                     game = RuneDecipherGame(user_id, None, None, self.db_path, mode="Practice")
                     game.on_win = self.on_training_win
                     game.on_loss = self.on_training_loss
                     game.load_state(state)
                     
                     try:
                         game.message = await interaction.channel.fetch_message(message_id) 
                     except: pass 
                     
                     await interaction.response.send_message("⚙️ **Resuming Training Simulation...**", ephemeral=False)
             except Exception as e:
                 await interaction.response.send_message(f"Error resuming training: {e}. Starting new.", ephemeral=False)
                 game = None
                 
        if not game:
             # Start New Practice Game
             from .game.minigames.runedecipher import RuneDecipherGame
             game = RuneDecipherGame(user_id, self.on_training_win, self.on_training_loss, self.db_path, mode="Practice")
             
             # Init DB Entry (Overwrite is fine for Practice)
             import json
             initial_state = {
                "secret": game.secret,
                "pool": game.pool,
                "attempts": game.attempts,
                "history": [],
                "eliminated": [],
                "current_guess": [],
                "finished": False,
                "rune_colors": game.rune_colors,
                "mode": "Practice"
            }
             async with aiosqlite.connect(self.db_path) as db:
                await db.execute("""
                    INSERT INTO nightmare_games (user_id, start_time, state_data, finished, message_id)
                    VALUES (?, ?, ?, 0, NULL)
                    ON CONFLICT(user_id) DO UPDATE SET 
                        start_time = excluded.start_time,
                        state_data = excluded.state_data,
                        finished = 0,
                        message_id = NULL
                """, (user_id, datetime.datetime.now().isoformat(), json.dumps(initial_state)))
                await db.commit()

             await interaction.response.send_message("⚙️ **Training Simulation Initialized.**\n*This does not count towards Ascension.*", ephemeral=False)

        msg = await interaction.original_response()
        game.message = msg
        game.message_id = msg.id
        
        # SAVE MESSAGE ID
        async with aiosqlite.connect(self.db_path) as db:
             await db.execute("UPDATE nightmare_games SET message_id = ? WHERE user_id = ?", (msg.id, user_id))
             await db.commit()
             
        await msg.edit(content=None, embed=None, view=game)

    async def on_training_win(self, interaction: Interaction):
        import aiosqlite
        # Update DB Finished State so game is no longer active
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE nightmare_games SET finished = 1 WHERE user_id = ?", (interaction.user.id,))
            await db.commit()

        embed = discord.Embed(
            title="⚙️ Simulation Complete",
            description="You have successfully deciphered the runes.\n\n**Result:** Success\n**Rewards:** None (Practice Mode)\n\n*You feel ready for the real Nightmare.*",
            color=discord.Color.light_grey()
        )
        if interaction.response.is_done():
             await interaction.followup.send(embed=embed)
        else:
             await interaction.response.send_message(embed=embed)

    async def on_training_loss(self, interaction: Interaction, secret):
        import aiosqlite
        # Update DB Finished State so game is no longer active
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE nightmare_games SET finished = 1 WHERE user_id = ?", (interaction.user.id,))
            await db.commit()
            
        revealed = " ".join(secret)
        embed = discord.Embed(
            title="⚙️ Simulation Failed",
            description=f"You allowed the nightmare to consume you.\n\n**Secret was:** `{revealed}`\n**Consequence:** None (Practice Mode)",
            color=discord.Color.dark_grey()
        )
        if interaction.response.is_done():
             await interaction.followup.send(embed=embed)
        else:
             await interaction.response.send_message(embed=embed)
                 


async def setup(bot: commands.Bot):
    import importlib
    import helpers
    importlib.reload(helpers)
    await bot.add_cog(RankXP(bot))
