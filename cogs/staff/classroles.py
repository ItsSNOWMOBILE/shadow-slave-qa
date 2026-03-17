import asyncio
import logging
from collections import defaultdict

import discord
from discord.ext import commands

from core.config import config

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────────────────────────
# Role Configuration
# ────────────────────────────────────────────────────────────────────────────────

# The "God" role that grants max rank immediately
EMAN_ROLE_ID = config.get("eman_role_id", 982593948482670592)

# Roles that count towards the "Core" total
CORE_ROLES = {
    1054385316993191986,  # Reader Vanguard
    1054385299758780508,  # Comment Master
    1111969535755571220,  # Ardent Artifex
    1279861485794889808,  # Daring Dreamer
    1054385181248737360,  # Review Herald
    1054385309141454909,  # Chapter Legion
    1292622876960100352,  # Realm War Hero
    1111969291361845288,  # Wiki Warrior
    1289273356411211837,  # Ki Song's Immortal General
    1301623156590641244,  # War Architect
    1422819509399584829,  # Inktober Winner
}

# Staff roles that grant +1 Core bonus
STAFF_ROLES = {
    1283813017326190632,  # Guild Guide
    1270097330934386791,  # Bot Specialist
    982992302651899934,   # Moderators
    1127585799433633862,  # Reddit Moderators
    1274135005886414848,  # Ticketmaster
    1309609594397655090,
    1309609540299522048,
    1226701148187267124,
}

# The Target Class Roles (Value -> Role ID)
RANK_MAP = {
    1: 1054385323704074360,  # Beast
    2: 1054385326728159264,  # Monster
    3: 1054385329303453708,  # Demon
    4: 1054385332671492186,  # Devil
    5: 1054385335175483425,  # Tyrant
    6: 1054385338216366080,  # Terror
    7: 1054385340883935262,  # Titan
}

# Helper set for quick lookups of all possible outcome roles
ALL_CLASS_ROLES = set(RANK_MAP.values())

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class RoleListenerCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        # Per-user lock to prevent race conditions during rapid role changes
        self.locks = defaultdict(asyncio.Lock)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        # 1. Quick check: Did roles actually change?
        if before.roles == after.roles:
            return

        # 2. Analyze the change
        before_ids = {r.id for r in before.roles}
        after_ids = {r.id for r in after.roles}
        
        # If the sets are identical (reordered?), skip
        if before_ids == after_ids:
            return

        changed_ids = before_ids.symmetric_difference(after_ids)

        # 3. Recursion Guard
        # If the only roles that changed are the Class roles we manage, ignore it.
        # This prevents the bot from reacting to its own updates.
        if changed_ids.issubset(ALL_CLASS_ROLES):
            return

        # 4. Calculate Logic
        await self.recalculate_and_update(after)

    async def recalculate_and_update(self, member: discord.Member):
        """Calculates the target rank and updates the user safely."""
        
        # Acquire lock for this specific user
        async with self.locks[member.id]:
            
            user_role_ids = {r.id for r in member.roles}

            # --- Logic Calculation ---
            cores = 0
            
            # Check for "God" role override
            if EMAN_ROLE_ID in user_role_ids:
                cores = 7
            else:
                # Count Core Roles
                cores = len(user_role_ids.intersection(CORE_ROLES))
                
                # Check Staff Bonus (+1)
                if not user_role_ids.isdisjoint(STAFF_ROLES):
                    cores += 1
                
                # Cap at 7
                cores = min(cores, 7)

            # --- Role Application ---
            
            target_role_id = RANK_MAP.get(cores)
            
            # Find which Class roles the user currently has
            current_class_roles = [r for r in member.roles if r.id in ALL_CLASS_ROLES]
            
            # Identify roles to remove (any class role that isn't the target)
            to_remove = [r for r in current_class_roles if r.id != target_role_id]
            
            # Identify role to add
            to_add = None
            if target_role_id:
                # Check if they already have it
                if not any(r.id == target_role_id for r in current_class_roles):
                    role_obj = member.guild.get_role(target_role_id)
                    if role_obj:
                        to_add = role_obj

            # Execute API Calls
            try:
                if to_remove:
                    await member.remove_roles(*to_remove, reason="Shadow Slave Rank Update: Clean old ranks")
                
                if to_add:
                    await member.add_roles(to_add, reason=f"Shadow Slave Rank Update: {cores} Cores")
                    
            except discord.Forbidden:
                logger.warning("[RoleListener] Permission error updating %s (%s)", member.display_name, member.id)
            except discord.HTTPException as e:
                logger.error("[RoleListener] HTTP error updating %s: %s", member.display_name, e)

async def setup(bot):
    await bot.add_cog(RoleListenerCog(bot))