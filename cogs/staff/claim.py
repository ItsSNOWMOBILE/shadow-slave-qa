import os

import aiosqlite
import discord
from discord import Interaction, app_commands
from discord.ext import commands

from helpers import is_staff, is_fstaff
from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

DB_PATH = config.get("roles_db_path", "data/roles.db")
LOG_CHANNEL_ID = config.get("log_channel_id", 1184998625055604866)

ROLES_CONFIG = {
    "restricted_staff": [1301644329231581235],
    "event_roles": [1305981878108553286, 1338909335081848962, 1338909194895626250],
    "coord_roles": [1309609594397655090],
    "bot_roles": [1311427390903422986, 1270097330934386791],
    "jail_roles": [1310404855034155071],
    "moderator_roles": [982992302651899934],
    "senior_roles": [1309609540299522048],
    "server_architect_roles": [1270097330934386791],
    "ticketmaster_role": [1274135005886414848, 1434690201455956009],
    "ticketmaster_roles": [
        1153466567011602472, 1054385299758780508, 1054385309141454909,
        1054385316993191986, 1054385181248737360, 1338909194895626250,
        1338909335081848962
    ],
    "artist_assigner_role": 1331118442232807437,
    "artist_target_role": 1304226785990283325
}

VERIFY_CONFIG = {
    "unverified": 1298360242152673362,
    "verified": 1141869498215968808,
    "verify_url": "https://discord.com/channels/982182985862377522/1298293087176757288/1308442285989429338"
}

TICKET_PARENT_ID = 1274120811434737726

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class RoleManagementCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS jailed_users (
                    user_id INTEGER PRIMARY KEY,
                    roles TEXT
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS artists (
                    artist_id INTEGER PRIMARY KEY,
                    name TEXT,
                    genre TEXT
                )
            """)
            await db.commit()

    # ────────────────────────────────────────────────────────────────────────────────
    # Commands
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="assign", description="Assign or remove roles from a user.")
    @app_commands.check(is_staff)
    @app_commands.describe(role="Select a role")
    async def role(self, interaction: Interaction,
                   user: discord.Member,
                   role: discord.Role):

        guild = interaction.guild

        # 1. Developer Bypass
        if interaction.user.id == config.get("owner_id", 1125935493029310595):
            await self._toggle_role(interaction, user, role, bypass=True)
            return

        # 2. Setup Permission Variables
        get_role = lambda rid: guild.get_role(rid)
        has_role = lambda rids: any(get_role(r) in interaction.user.roles for r in rids)

        restricted_role = get_role(ROLES_CONFIG["restricted_staff"][0])

        is_senior = has_role(ROLES_CONFIG["senior_roles"] + ROLES_CONFIG["server_architect_roles"])
        is_mod = has_role(ROLES_CONFIG["moderator_roles"])
        is_tm = has_role(ROLES_CONFIG["ticketmaster_role"])
        is_coord = has_role(ROLES_CONFIG["coord_roles"])

        is_fanart_mod = get_role(ROLES_CONFIG["artist_assigner_role"]) in interaction.user.roles

        is_fanart_action = False
        if is_fanart_mod:
            if role.id == ROLES_CONFIG["artist_target_role"] or role.id in ROLES_CONFIG["ticketmaster_roles"]:
                is_fanart_action = True

        has_higher_perms = is_senior or is_mod

        # 3. Validation Checks
        is_user_staff = any(
            r.position >= restricted_role.position and r.id != ROLES_CONFIG["artist_assigner_role"]
            for r in interaction.user.roles
        )
        if not is_user_staff and not interaction.user.guild_permissions.administrator and not is_fanart_action:
            return await interaction.response.send_message("⛔ You lack permission to use this command.", ephemeral=True)

        if role.id in ROLES_CONFIG["bot_roles"]:
            return await interaction.response.send_message("⛔ You cannot assign or remove this role.", ephemeral=True)

        if not has_higher_perms:
            if is_tm and role.id not in ROLES_CONFIG["ticketmaster_roles"] and not is_fanart_action:
                return await interaction.response.send_message("⛔ You can only assign specific Ticket Master roles.", ephemeral=True)

            if is_coord and role.id not in ROLES_CONFIG["event_roles"] and not is_fanart_action:
                return await interaction.response.send_message("⛔ You can only assign Event roles.", ephemeral=True)

            if is_fanart_mod and not is_tm and not is_coord and not is_fanart_action:
                return await interaction.response.send_message("⛔ You can only assign Artist or Ticket Master roles.", ephemeral=True)

        if not is_senior and not interaction.user.guild_permissions.administrator and role.position >= restricted_role.position:
            return await interaction.response.send_message("⛔ Only Senior Staff can assign staff roles.", ephemeral=True)

        if role.position >= interaction.user.top_role.position:
            return await interaction.response.send_message("⛔ You cannot assign roles at or above your level.", ephemeral=True)

        # 4. Special Logic: Jailing
        if role.id in ROLES_CONFIG["jail_roles"]:
            if has_higher_perms:
                await self._handle_jail_logic(interaction, user, role)
            else:
                await interaction.response.send_message("⛔ You do not have permission to jail users.", ephemeral=True)
            return

        # 5. Special Logic: Artist Blacklist Check
        if role.id == ROLES_CONFIG["artist_target_role"]:
            async with aiosqlite.connect(DB_PATH) as db:
                async with db.execute("SELECT 1 FROM artists WHERE artist_id = ?", (user.id,)) as cursor:
                    if await cursor.fetchone():
                        return await interaction.response.send_message(
                            f"⚠️ {user.mention} is blacklisted from the Artist role.", ephemeral=True
                        )

        # 6. Standard Assignment
        await self._toggle_role(interaction, user, role)

    async def _toggle_role(self, interaction, user, role, bypass=False):
        """Helper to add/remove role and log it."""
        try:
            if role in user.roles:
                await user.remove_roles(role)
                action = "removed from"
            else:
                await user.add_roles(role)
                action = "assigned to"

            await interaction.response.send_message(f"✅ {role.name} has been {action} {user.mention}.")
            await self.log_assignment(interaction, user, role, action)
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ I do not have permission to manage this role (hierarchy issue).", ephemeral=True
            )

    async def _handle_jail_logic(self, interaction, user, jail_role):
        """Handles saving roles, stripping them, and applying jail role (or reversing it)."""
        guild = interaction.guild

        # Check if Unjailing
        if jail_role in user.roles:
            async with aiosqlite.connect(DB_PATH) as db:
                async with db.execute(
                    "SELECT roles FROM jailed_users WHERE user_id = ?", (user.id,)
                ) as cursor:
                    result = await cursor.fetchone()

                if result:
                    role_ids = [int(r) for r in result[0].split(",") if r]
                    roles_to_restore = [guild.get_role(rid) for rid in role_ids if guild.get_role(rid)]

                    try:
                        await user.edit(roles=roles_to_restore)
                        await db.execute("DELETE FROM jailed_users WHERE user_id = ?", (user.id,))
                        await db.commit()

                        await interaction.response.send_message(f"🔓 {user.mention} has been unjailed and roles restored.")

                        log_channel = guild.get_channel(LOG_CHANNEL_ID)
                        if log_channel:
                            names = ", ".join([r.name for r in roles_to_restore])
                            await log_channel.send(
                                f"**Unjail Action**: {user.mention} unjailed by {interaction.user.mention}. Restored: {names}"
                            )
                    except Exception as e:
                        await interaction.response.send_message(f"❌ Error restoring roles: {e}", ephemeral=True)
                else:
                    await interaction.response.send_message(
                        f"⚠️ No stored roles found for {user.mention}. Manually remove the jail role.", ephemeral=True
                    )
            return

        # Safety: cannot jail staff
        restricted_role = guild.get_role(ROLES_CONFIG["restricted_staff"][0])
        if user.top_role.position >= restricted_role.position:
            return await interaction.response.send_message(
                embed=discord.Embed(title="You cannot jail a staff member!", color=0x62fc03), ephemeral=True
            )

        # Perform Jail
        booster_role = guild.premium_subscriber_role
        roles_to_save = [
            r.id for r in user.roles
            if r.id not in [guild.id] + ROLES_CONFIG["jail_roles"] + ([booster_role.id] if booster_role else [])
        ]
        roles_str = ",".join(map(str, roles_to_save))

        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT OR REPLACE INTO jailed_users (user_id, roles) VALUES (?, ?)", (user.id, roles_str)
            )
            await db.commit()

        try:
            await user.edit(roles=[jail_role])
            await interaction.response.send_message(f"🔒 {user.mention} has been jailed.")

            log_channel = guild.get_channel(LOG_CHANNEL_ID)
            if log_channel:
                await log_channel.send(f"**Jail Action**: {user.mention} jailed by {interaction.user.mention}.")
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to apply jail role: {e}", ephemeral=True)

    # ────────────────────────────────────────────────────────────────────────────────
    # Artist Blacklist
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="blacklist", description="Blacklist a user from the verified artist role.")
    @app_commands.check(is_fstaff)
    async def blacklist_user(self, interaction: Interaction, user: discord.Member):
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("SELECT 1 FROM artists WHERE artist_id = ?", (user.id,)) as cursor:
                if await cursor.fetchone():
                    return await interaction.response.send_message(
                        f"⚠️ {user.mention} is already blacklisted.", ephemeral=True
                    )

            await db.execute("INSERT INTO artists (artist_id) VALUES (?)", (user.id,))
            await db.commit()

        await interaction.response.send_message(
            f"🚫 {user.mention} has been blacklisted from the Artist role.", ephemeral=True
        )

    # ────────────────────────────────────────────────────────────────────────────────
    # Force Verify
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name='force', description="Force someone to verify")
    @app_commands.check(is_staff)
    @app_commands.describe(dm_user="DM the user")
    async def force_verify(self, interaction: Interaction, user: discord.Member, dm_user: bool = True):
        unverified = interaction.guild.get_role(VERIFY_CONFIG["unverified"])
        verified = interaction.guild.get_role(VERIFY_CONFIG["verified"])

        if not unverified or not verified:
            return await interaction.response.send_message("❌ Configuration error: Roles not found.", ephemeral=True)

        await user.add_roles(unverified)
        if verified in user.roles:
            await user.remove_roles(verified)

        msg = f"🔨 {user.mention} has been forced to verify state."

        if dm_user:
            embed = discord.Embed(
                title="Verification Required",
                description=f"Please verify yourself here: {VERIFY_CONFIG['verify_url']}",
                color=discord.Color.red()
            )
            try:
                await user.send(embed=embed)
                msg += " (User DMed)"
            except discord.Forbidden:
                msg += " (Could not DM user)"

        await interaction.response.send_message(msg, ephemeral=True)

    # ────────────────────────────────────────────────────────────────────────────────
    # Ticket Ping
    # ────────────────────────────────────────────────────────────────────────────────

    @app_commands.command(name='ping', description='Ping a staff member or user in a ticket thread.')
    @app_commands.check(is_staff)
    async def ping_ticket(self, interaction: Interaction, user: discord.Member = None, role: discord.Role = None):
        lowest_staff_id = 1301644329231581235

        if user is None and role is None:
            return await interaction.response.send_message("⚠️ Please specify a user or role.", ephemeral=True)
        if user and role:
            return await interaction.response.send_message("⚠️ Specify only one (User OR Role).", ephemeral=True)

        is_ticket_thread = isinstance(interaction.channel, discord.Thread) and interaction.channel.parent_id == TICKET_PARENT_ID

        if is_ticket_thread:
            if user:
                await interaction.channel.send(f"{user.mention}")
                await interaction.response.send_message('pong!', ephemeral=True)
            if role:
                lowest_staff_role = interaction.guild.get_role(lowest_staff_id)
                if lowest_staff_role and role.position <= lowest_staff_role.position:
                    await interaction.response.send_message("⚠️ You cannot ping that role here.", ephemeral=True)
                else:
                    await interaction.channel.send(f"{role.mention}")
                    await interaction.response.send_message('pong!', ephemeral=True)
        else:
            await interaction.response.send_message("❌ This command only works in ticket threads.", ephemeral=True)

    # ────────────────────────────────────────────────────────────────────────────────
    # Logging
    # ────────────────────────────────────────────────────────────────────────────────

    async def log_assignment(self, interaction: Interaction, user: discord.Member, role: discord.Role, action: str):
        embed = discord.Embed(
            title="Role Assignment Log",
            description=f"**Action**: Role {action}\n**Role**: {role.name}\n**User**: {user.mention}\n**By**: {interaction.user.mention}",
            color=discord.Color.green() if "assigned" in action else discord.Color.red()
        )
        embed.set_footer(text=f"Role ID: {role.id} | User ID: {user.id}")

        log_channel = interaction.guild.get_channel(LOG_CHANNEL_ID)
        if log_channel:
            await log_channel.send(embed=embed)


async def setup(bot):
    await bot.add_cog(RoleManagementCog(bot))
