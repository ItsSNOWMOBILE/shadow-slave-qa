"""fishing.py — Main fishing system cog (Components v2 + autocomplete edition)."""

import random
import re
import time
import uuid
from datetime import date, datetime, timezone

import aiosqlite

import discord
from discord import ButtonStyle, Color, Interaction, app_commands
from discord.ext import commands, tasks
from discord.ui import (
    ActionRow, Button, Container, LayoutView, Section,
    Select, Separator, TextDisplay,
)

from core.config import config
from helpers import is_staff
from . import db, db_social
from .constants import (
    ACHIEVEMENTS, ALL_CONSUMABLES, ALL_GEAR, BAITS, BOATS, BOSS_BASE_DAMAGE,
    BOSSES, BUFFS, CHALLENGE_CASTS, CHALLENGE_TIMEOUT, CODEX_TIER_REWARDS,
    CREW_MAX_LEVEL, CREW_MAX_MEMBERS, CREW_PERKS,
    CREW_SHOP, CREW_XP_PER_CATCH, CREW_XP_TABLE, DAILY_BONUS_MULT, DAILY_QUEST_COUNT,
    ENCHANT_BACKFIRE_RATE, ENCHANT_BONUS_TYPES, ENCHANT_FAIL_RATE,
    ENCHANT_SUCCESS_RATE, ENCHANT_SLOTS, ENCHANT_TIERS,
    DURABILITY_LOSS, DURABILITY_LOSS_ESCAPED,
    ESCAPE_COIN_PENALTY, ESCAPE_PENALTY_PCT, EXPEDITION_RARE_DROPS, EXPEDITION_ROUTES, FISH, GEAR_SLOT, HOOKS, LINES, LURES,
    MAX_LEVEL, NIGHT_BONUS_MULT, NIGHT_HOURS, PRESTIGE_COIN_BONUS_PCT, PRESTIGE_COIN_COST_BASE,
    PRESTIGE_XP_BONUS_PCT, QUEST_POOL,
    REELS, RODS, TACKLE_BOXES, TIER_COLOR, TIER_GEM,
    TIER_LABEL, TITLES, TOTAL_FISH, TOURNAMENT_TIER_POINTS, VESTS,
    WEATHER_DURATION_SECS, WEATHER_STATES, ZONE_ORDER, ZONES,
    _dur_bar, calculate_catch, e, level_from_xp, prestige_coin_cost, roll_fish, xp_progress,
)


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

SHOP_CATEGORIES = [
    ("Rods",         RODS),
    ("Reels",        REELS),
    ("Lines",        LINES),
    ("Hooks",        HOOKS),
    ("Tackle Boxes", TACKLE_BOXES),
    ("Vests",        VESTS),
    ("Boats",        BOATS),
    ("Baits",        BAITS),
    ("Lures",        LURES),
    ("Buffs",        BUFFS),
    ("Crew Shop",    CREW_SHOP),
]

TIER_STYLE: dict[str, ButtonStyle] = {
    "common":    ButtonStyle.secondary,
    "uncommon":  ButtonStyle.success,
    "rare":      ButtonStyle.primary,
    "epic":      ButtonStyle.danger,
    "legendary": ButtonStyle.danger,
    "mythic":    ButtonStyle.danger,
}


def _xp_bar(xp_in: int, xp_need: int, width: int = 14) -> str:
    fill = int((xp_in / xp_need) * width) if xp_need else width
    return "█" * fill + "░" * (width - fill)



def _fish_zones(fish_id: str) -> list[str]:
    """Zone names whose fish pool contains this fish_id."""
    return [
        z["name"] for z in ZONES.values()
        if any(fish_id in pool for pool in z["fish"].values())
    ]


class _Panel(LayoutView):
    """Throwaway LayoutView for single-Container one-shot messages."""
    def __init__(self, container: Container):
        super().__init__(timeout=None)
        self.add_item(container)


# ---------------------------------------------------------------------------
# /fish result layout
# ---------------------------------------------------------------------------

class FishCatchLayout(LayoutView):
    """Components v2 display for a single fishing cast result. Non-interactive."""

    def __init__(
        self, *,
        fish_id: str,
        tier: str,
        weight: float,
        xp: int,
        coins: int,
        escaped: bool,
        profile: dict,
        zone: dict,
        cooldown: int,
        is_new: bool,
        leveled_up: bool,
        new_level: int,
        record_broken: bool,
        new_badges: list[str],
        daily_bonus: bool = False,
        challenge_cast: int = 0,
        user_mention: str = "",
        escape_penalty: int = 0,
        rod_dur: int = -1,
        rod_max_dur: int = 1,
        is_night: bool = False,
        weather: dict | None = None,
    ):
        super().__init__(timeout=None)
        self.fish_data      = FISH[fish_id]
        self.fish_id        = fish_id
        self.tier           = tier
        self.weight         = weight
        self.xp             = xp
        self.coins          = coins
        self.escaped        = escaped
        self.profile        = profile
        self.zone           = zone
        self.cooldown       = cooldown
        self.is_new         = is_new
        self.leveled_up     = leveled_up
        self.new_level      = new_level
        self.record_broken  = record_broken
        self.new_badges     = new_badges
        self.daily_bonus    = daily_bonus
        self.challenge_cast = challenge_cast
        self.user_mention   = user_mention
        self.escape_penalty = escape_penalty
        self.rod_dur        = rod_dur
        self.rod_max_dur    = rod_max_dur
        self.is_night       = is_night
        self.weather        = weather
        self.add_item(self._build())

    def _build(self) -> Container:
        fish_name = self.fish_data["name"]

        if self.escaped:
            c = Container(accent_color=Color(0x808080))
            c.add_item(TextDisplay("## 💨 The One That Got Away…"))
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            esc_btn = Button(label="Escaped!", disabled=True, style=ButtonStyle.secondary)
            c.add_item(Section(
                f"{e(self.fish_id)} **{fish_name}** slipped off the hook.\n"
                f"*Hot streak reset · -{self.escape_penalty:,} coins*",
                accessory=esc_btn,
            ))

        else:
            c = Container(accent_color=Color(TIER_COLOR[self.tier]))

            # Header
            if self.is_new:
                header = "# ✨ New Species Discovered!"
            elif self.tier == "mythic":
                header = "# 🌌 Mythic Catch! Unbelievable!"
            elif self.tier == "legendary":
                header = "# 🌟 Legendary Catch!"
            elif self.tier == "epic":
                header = "# 💜 Epic Catch!"
            else:
                header = "# 🎣 Fish Caught!"
            c.add_item(TextDisplay(header))
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

            # Fish info
            tier_btn = Button(
                label=TIER_LABEL[self.tier],
                disabled=True,
                style=TIER_STYLE[self.tier],
            )
            c.add_item(Section(
                f"{e(self.fish_id)}  **{fish_name}**\n"
                f"{e(TIER_GEM[self.tier])} {TIER_LABEL[self.tier]}  ·  **{self.weight:,.2f} kg**",
                accessory=tier_btn,
            ))
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

            # XP / coins / streak
            lv, xp_in, xp_need = xp_progress(self.profile["total_xp"])
            if xp_need:
                bar     = _xp_bar(xp_in, xp_need, 12)
                xp_line = f"**+{self.xp:,} XP**  `Lv.{lv}` {bar} {xp_in:,}/{xp_need:,}"
            else:
                xp_line = f"**+{self.xp:,} XP**  ·  **MAX LEVEL** — Prestige to continue!"

            streak = self.profile["hot_streak"]
            if streak >= 20:
                streak_txt = f"{e('icon_hot_streak')} **{streak}** 🔥🔥🔥 On Fire!"
            elif streak >= 5:
                streak_txt = f"{e('icon_hot_streak')} **{streak}** catch streak!"
            else:
                streak_txt = f"Streak: **{streak}**"

            c.add_item(TextDisplay(
                f"{xp_line}\n"
                f"**+{self.coins:,}** {e('gem_legendary')}  ·  {streak_txt}"
            ))

            # Bonus callouts
            if self.leveled_up:
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(f"⬆️ **Level Up!**  You reached **Level {self.new_level}**!"))

            if self.record_broken:
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(
                    f"🏆 **Server Record!**  New record: **{self.weight:,.2f} kg**!"
                ))

            if self.new_badges:
                badges_txt = "  ".join(
                    f"{e(b)} **{(ACHIEVEMENTS.get(b) or TITLES.get(b, {})).get('name', b)}**"
                    for b in self.new_badges
                )
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(f"🎖️ **Achievement Unlocked!**  {badges_txt}"))

            if self.daily_bonus:
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(f"🌟 **Fish of the Day!**  ×{DAILY_BONUS_MULT:.0f} XP & Coins"))

            if self.is_night:
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(f"🌙 **Night Fishing**  +{int((NIGHT_BONUS_MULT - 1) * 100)}% XP & Coins"))

            if self.weather and any(
                self.weather.get(k, 1.0) != 1.0
                for k in ("xp_mult", "coin_mult", "weight_mult")
            ):
                w = self.weather
                mods = []
                if w["xp_mult"] != 1.0:
                    mods.append(f"{'+'  if w['xp_mult']>1 else ''}{int((w['xp_mult']-1)*100)}% XP")
                if w["coin_mult"] != 1.0:
                    mods.append(f"{'+'  if w['coin_mult']>1 else ''}{int((w['coin_mult']-1)*100)}% coins")
                if w["weight_mult"] != 1.0:
                    mods.append(f"{'+'  if w['weight_mult']>1 else ''}{int((w['weight_mult']-1)*100)}% weight")
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(
                    f"{w['emoji']} **{w['name']}**  {' · '.join(mods)}"
                ))

            if self.challenge_cast > 0:
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(f"⚔️ **Challenge cast {self.challenge_cast}/{CHALLENGE_CASTS}** recorded!"))

        # Durability bar (always shown if rod durability is tracked)
        if self.rod_dur >= 0:
            bar = _dur_bar(self.rod_dur, self.rod_max_dur)
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            c.add_item(TextDisplay(f"🎣 **Rod**  {bar}  `{self.rod_dur}/{self.rod_max_dur}`"))

        # Footer (both branches)
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        mention_prefix = f"{self.user_mention}  " if self.user_mention else ""
        footer = f"{mention_prefix}\n-# 📍 {self.zone['name']}  ·  Next cast in **{self.cooldown}s**"
        if not self.escaped:
            footer += f"  ·  Coins: **{self.profile['coins']:,}**"
        c.add_item(TextDisplay(footer))
        return c


# ---------------------------------------------------------------------------
# /fishing guide layout
# ---------------------------------------------------------------------------

_GUIDE: list[tuple[str, str, list[tuple[str, str]]]] = [
    (
        "🎣  Welcome to Fishing!",
        "Cast your line, reel in rare fish, collect epic gear, and conquer the leaderboard. "
        "This guide covers everything you need to get started.",
        [
            ("Quick Start",
             "1. Use `/fish` to cast your line\n"
             "2. Wait out the cooldown — then cast again\n"
             "3. Earn **XP** and **coins** with every successful catch\n"
             "4. Spend coins on better gear with `/fishing shop`"),
            ("Your First Goal",
             "You start at **Novice Pond**. Catch a few fish, hit **Level 5**, "
             "and the **River Delta** unlocks with more diverse fish.\n\n"
             "Track your progress anytime with `/fishing profile`."),
        ],
    ),
    (
        "⚙️  Gear & Equipment",
        "Your loadout has **9 gear slots**. Better gear means more XP, better drops, "
        "and access to tougher zones.",
        [
            ("Core Slots  *(always have one equipped)*",
             "🎣 **Rod** — boosts your XP multiplier per catch\n"
             "🌀 **Reel** — controls your cast cooldown (lower = faster)\n"
             "🪢 **Line** — reduces the chance a fish escapes\n"
             "🪝 **Hook** — improves how heavy your catches can be"),
            ("Optional Slots",
             "📦 **Tackle Box** — increases rare+ fish probability\n"
             "🦺 **Vest** — adds a flat coin bonus to every catch\n"
             "⛵ **Boat** — required to access ocean zones\n"
             "🎯 **Lure** — passive bonus while equipped, never consumed\n"
             "🪱 **Bait** — consumed each cast, strong tier-weight boosts"),
            ("How to Gear Up",
             "• Browse: `/fishing shop`  *(buy button right in the UI!)*\n"
             "• Or type: `/fishing buy` and search by item name\n"
             "• Equip from your inventory: `/fishing equip`\n"
             "• Remove optional slots: `/fishing unequip`"),
        ],
    ),
    (
        "🗺️  Zones & Travel",
        "Each zone has a unique fish pool and rarity spread. "
        "Harder zones = rarer fish, but they come with requirements.",
        [
            ("Zone Requirements",
             "🔒 **Level** — most zones need a minimum fishing level\n"
             "⛵ **Boat** — ocean zones need a Rowboat, Vessel, or Shadow Galleon\n"
             "⭐ **Prestige** — the deepest zones require at least Prestige 1"),
            ("Travelling",
             "• Open the zone map: `/fishing zones`\n"
             "• Click **Travel Here** on any accessible zone — it's instant!\n"
             "• Your current zone is shown in `/fishing profile`"),
            ("Zone Highlights",
             "🌊 **Novice Pond** — Level 1, common/uncommon starters\n"
             "⚡ **Storm Bay** — Level 25, epic/legendary storms\n"
             "🌀 **Void Rift** — Level 50, legendary/mythic only\n"
             "🌌 **Nameless Deep** — Prestige 1+, pure mythic fish"),
        ],
    ),
    (
        "🧪  Baits, Lures & Buffs",
        "Consumables give you temporary or per-cast advantages on top of your gear.",
        [
            ("Baits  *(consumed per cast)*",
             "• Shift the **tier weight** of your catch upward\n"
             "• Higher-grade baits = much better rare+ chances\n"
             "• Auto-unequips when you run out — restock in the shop"),
            ("Lures  *(passive, stay equipped)*",
             "• **Frenzy Lure** — reduces cast cooldown\n"
             "• **Precision Lure** — lowers escape chance\n"
             "• Others boost XP, coins, or catch weight\n"
             "• Equip with `/fishing equip`, never consumed"),
            ("Buffs  *(1-hour timed)*",
             "• Buy from the shop and activate with `/fishing use`\n"
             "• Lasts **1 hour** from activation\n"
             "• Stacks with gear and lure bonuses\n"
             "• Check your active buff in `/fishing profile`"),
        ],
    ),
    (
        "⭐  Progression & Endgame",
        "There's always something to chase — levels, prestige, titles, and a full codex.",
        [
            ("Leveling Up",
             "• Every successful catch awards XP\n"
             "• Better rods multiply your XP gain\n"
             "• Maintaining a **catch streak** adds bonus XP\n"
             "• Level cap is **100** — then prestige becomes available"),
            ("Prestige System",
             "• Hit Level 100, then use `/fishing prestige`\n"
             "• Your level resets to 1 — codex & achievements stay\n"
             "• **+5% XP** and **−1s cooldown** per prestige, permanently\n"
             "• Unlocks exclusive zones and cosmetic titles"),
            ("Codex, Titles & Achievements",
             "• The **Codex** tracks all 60 fish species you've caught\n"
             "• Earn **achievement badges** for milestones and rare finds\n"
             "• Unlock **titles** to display on your profile\n"
             "• Browse your collection: `/fishing codex`\n"
             "• Set a title: `/fishing title`"),
        ],
    ),
    (
        "⚓  Expeditions",
        "Send your boat on a passive voyage and collect the haul when you get back. "
        "No casting required — just launch, wait, and collect.",
        [
            ("How It Works",
             "• Use `/fishing expedition` to open the expedition panel\n"
             "• Pick a **route** and a **duration**, then set sail\n"
             "• Come back when the timer is up to collect your loot\n"
             "• You can still cast normally while an expedition is running"),
            ("Routes",
             "⚓ **Coastal Waters** — Short trips, common to rare fish\n"
             "🌊 **Open Sea** — Longer voyages, uncommon to epic returns\n"
             "🌌 **Abyss Route** — Endgame only. Epic to mythic. Best loot in the game.\n\n"
             "Each route has **2h, 6h, and 12h** options — longer trips return more fish and better loot."),
            ("Boat Requirements",
             "• Coastal Waters — any boat\n"
             "• Open Sea — **Fishing Vessel** or better\n"
             "• Abyss Route — **Shadow Galleon** required\n\n"
             "Some items drop *exclusively from expeditions* and can't be found by casting."),
        ],
    ),
    (
        "⚔️  Sea Bosses",
        "Occasionally while casting, a Sea Boss will erupt from the water. "
        "Everyone fishing in the same zone can join the fight — deal damage, survive the window, split the loot.",
        [
            ("The Three Bosses",
             f"🦈 **Saltjaw the Ancient** — 600 HP · Solo-able · Coastal zones · 10 min\n"
             f"🐙 **The Kraken** — 2,000 HP · 2+ players needed · Deep zones · 15 min\n"
             f"🌌 **Void Leviathan** — 6,000 HP · 3+ players needed · Endgame zones · 25 min"),
            ("Combat",
             "• Your **damage per hit** scales with rod tier, hook tier, and prestige level\n"
             "• Each player has a **20-second cooldown** between attacks — coordinate with allies!\n"
             "• Loot is split proportionally by damage dealt — the harder you hit, the more you earn\n"
             "• If the boss isn't defeated before the timer runs out, no loot is awarded"),
            ("Tips",
             "• Upgrade your rod and hook before hunting bosses — they directly affect your DPS\n"
             "• The Kraken and Leviathan require multiple players, so call for help in chat\n"
             "• Boss kills count toward achievements and unlock titles"),
        ],
    ),
    (
        "🏴‍☠️  Crews & Daily Quests",
        "Two systems to keep the grind rewarding beyond solo play.",
        [
            ("Fishing Crews",
             "• Form a permanent crew of up to **10 members** with `/fishing crew create`\n"
             "• Every catch by any member earns the crew **XP**\n"
             "• Crew levels up to **Level 20**, unlocking passive perks for everyone:\n"
             "```\n"
             "Lv.  3  Bonus catch chance\n"
             "Lv.  5  Rare fish rate up\n"
             "Lv.  8  Coin bonus\n"
             "Lv. 10  XP bonus\n"
             "Lv. 15  Epic fish rate up\n"
             "Lv. 20  Legendary fish rate up\n"
             "```\n"
             "• Use `/fishing crew leaderboard` to see the top crews on the server"),
            ("Daily Quests",
             "• Three quests refresh every day at **midnight**\n"
             "• Types include: catch targets, specific tiers or zones, weight records, "
             "expedition completions, and boss participation\n"
             "• Complete all 3 in a day to keep your **streak** — streaks give bonus rewards\n"
             "• Use `/fishing quests` to view progress and claim rewards"),
        ],
    ),
]


class GuideLayout(LayoutView):
    def __init__(self, author_id: int):
        super().__init__(timeout=180)
        self.author_id = author_id
        self.page = 0
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        title, intro, sections = _GUIDE[self.page]
        c = Container(accent_color=Color(0x3498DB))
        c.add_item(TextDisplay(f"# {title}\n{intro}"))
        for sec_title, sec_body in sections:
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            c.add_item(TextDisplay(f"### {sec_title}\n{sec_body}"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        nav = ActionRow()
        prev = Button(label="◀ Prev", style=ButtonStyle.secondary, disabled=(self.page == 0))
        prev.callback = self._prev
        nav.add_item(prev)
        nav.add_item(Button(
            label=f"Page {self.page + 1} / {len(_GUIDE)}",
            disabled=True, style=ButtonStyle.secondary,
        ))
        nxt = Button(label="Next ▶", style=ButtonStyle.secondary, disabled=(self.page == len(_GUIDE) - 1))
        nxt.callback = self._next
        nav.add_item(nxt)
        c.add_item(nav)
        return c

    async def _prev(self, interaction: Interaction):
        self.page -= 1; self._update()
        await interaction.response.edit_message(view=self)

    async def _next(self, interaction: Interaction):
        self.page += 1; self._update()
        await interaction.response.edit_message(view=self)

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your guide!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# /fishing profile layout
# ---------------------------------------------------------------------------

class ProfileLayout(LayoutView):
    def __init__(
        self, target: discord.Member | discord.User, profile: dict,
        gear: dict, codex: dict, earned: list, buff_row, author_id: int,
    ):
        super().__init__(timeout=120)
        self.target    = target
        self.profile   = profile
        self.gear      = gear
        self.codex     = codex
        self.earned    = earned
        self.buff_row  = buff_row
        self.author_id = author_id
        self.add_item(self._build())

    def _build(self) -> Container:
        p = self.profile
        lv, xp_in, xp_need = xp_progress(p["total_xp"])
        bar = _xp_bar(xp_in, xp_need, 16)
        xp_line = (
            f"`Lv.{lv}` {bar} {xp_in:,}/{xp_need:,} XP"
            if xp_need else f"`Lv.{MAX_LEVEL}` — **PRESTIGE READY** ⭐"
        )

        c = Container(accent_color=Color(0x3498DB))

        # Header
        prestige_stars = "⭐" * p["prestige"] if p["prestige"] else ""
        title_data = TITLES.get(p.get("title") or "", {})
        title_str  = f"{e(p['title'])} *{title_data.get('name','')}*  " if p.get("title") else ""
        c.add_item(TextDisplay(
            f"# 🎣 {self.target.display_name}'s Fishing Profile\n"
            f"{title_str}{prestige_stars}"
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Level bar as a Section
        lvl_badge = Button(label=f"Lv. {lv}", disabled=True, style=ButtonStyle.primary)
        c.add_item(Section(xp_line, accessory=lvl_badge))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Stats
        zone_name  = ZONES[p["zone_id"]]["name"]
        streak     = p["hot_streak"]
        streak_txt = f"🔥 {streak}" if streak >= 5 else str(streak)
        c.add_item(TextDisplay(
            f"**Coins:** {p['coins']:,} {e('gem_legendary')}  ·  "
            f"**Catches:** {p['total_catches']:,}  ·  "
            f"**Streak:** {streak_txt}\n"
            f"**Codex:** {len(self.codex)}/60  ·  "
            f"**Prestige:** {p['prestige']}  ·  "
            f"**Zone:** {zone_name}"
        ))

        # Gear
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        slots = [
            ("rod","Rod"), ("reel","Reel"), ("line","Line"), ("hook","Hook"),
            ("tackle_box","Tackle Box"), ("vest","Vest"), ("boat","Boat"),
            ("lure","Lure"), ("bait","Bait"),
        ]
        gear_lines = []
        for slot, label in slots:
            iid = self.gear.get(slot)
            if iid:
                name = (ALL_GEAR.get(iid) or ALL_CONSUMABLES.get(iid, {})).get("name", iid)
                gear_lines.append(f"**{label}:** {e(iid)} {name}")
        c.add_item(TextDisplay(
            "### ⚙️ Gear\n" + ("\n".join(gear_lines) if gear_lines else "*Nothing equipped*")
        ))

        # Active buff
        if self.buff_row:
            buff      = BUFFS.get(self.buff_row["buff_id"], {})
            secs_left = max(0, int(self.buff_row["expires_at"] - time.time()))
            mins      = secs_left // 60
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            c.add_item(TextDisplay(
                f"### 🧪 Active Buff\n"
                f"{e(self.buff_row['buff_id'])} **{buff.get('name','?')}** — {mins}m remaining"
            ))

        # Badges
        if self.earned:
            badge_row = " ".join(e(b) for b in sorted(self.earned) if b in ACHIEVEMENTS)
            if badge_row:
                c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
                c.add_item(TextDisplay(f"### 🎖️ Badges ({len(self.earned)})\n{badge_row}"))

        return c


# ---------------------------------------------------------------------------
# /fishing shop layout
# ---------------------------------------------------------------------------

class ShopLayout(LayoutView):
    def __init__(self, profile: dict, gear: dict, inv: list[dict], author_id: int):
        super().__init__(timeout=180)
        self.profile   = profile
        self.gear      = gear
        self.inv_map   = {i["item_id"]: i["quantity"] for i in inv}
        self.author_id = author_id
        self.cat_index = 0
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        cat_name, items = SHOP_CATEGORIES[self.cat_index]
        c = Container(accent_color=Color(0xF1C40F))
        c.add_item(TextDisplay(
            f"# 🏪 Fishing Shop — {cat_name}\n"
            f"Your coins: **{self.profile['coins']:,}** {e('gem_legendary')}"
        ))

        # Category selector
        cat_row = ActionRow()
        sel = Select(
            placeholder=f"Category: {cat_name}",
            options=[
                discord.SelectOption(label=n, value=str(i), default=(i == self.cat_index))
                for i, (n, _) in enumerate(SHOP_CATEGORIES)
            ],
        )
        sel.callback = self._on_category
        cat_row.add_item(sel)
        c.add_item(cat_row)
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Items
        for item_id, data in items.items():
            owned         = self.inv_map.get(item_id, 0)
            equipped_slot = GEAR_SLOT.get(item_id)
            is_equipped   = bool(equipped_slot and self.gear.get(equipped_slot) == item_id)
            price         = data.get("price", 0)
            can_afford    = self.profile["coins"] >= price
            req_crew_lv   = data.get("crew_level", 0)

            item_desc = data["desc"]
            if req_crew_lv:
                item_desc += f"\n-# Requires Crew Level {req_crew_lv}"

            if is_equipped:
                badge = Button(label="✅ Equipped", disabled=True, style=ButtonStyle.success)
            elif owned:
                badge = Button(label=f"Owned ×{owned}", disabled=True, style=ButtonStyle.secondary)
            elif can_afford:
                badge = Button(label=f"Buy — {price:,}", style=ButtonStyle.primary)
                badge.callback = self._make_buy_cb(item_id, data)
            else:
                badge = Button(label=f"{price:,} coins", disabled=True, style=ButtonStyle.secondary)

            c.add_item(Section(
                f"{e(item_id)} **{data['name']}**\n{item_desc}",
                accessory=badge,
            ))

        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay("-# After buying, use `/fishing equip` to put it on."))
        return c

    def _make_buy_cb(self, item_id: str, data: dict):
        async def callback(interaction: Interaction):
            uid        = str(interaction.user.id)
            price      = data.get("price", 0)
            req_crew   = data.get("crew_level", 0)

            if req_crew:
                crew = await db.get_crew_by_member(uid)
                if not crew:
                    await interaction.response.send_message(
                        "❌ You need to be in a crew to buy this item.", ephemeral=True
                    )
                    return
                crew_lv = _crew_level(crew["crew_xp"])
                if crew_lv < req_crew:
                    await interaction.response.send_message(
                        f"❌ Your crew needs to reach **Level {req_crew}** to unlock this item "
                        f"(currently Level {crew_lv}).", ephemeral=True
                    )
                    return

            ok = await db.spend_coins(uid, price)
            if not ok:
                await interaction.response.send_message("❌ Not enough coins!", ephemeral=True)
                return
            await db.add_item(uid, item_id, 1)
            new_profile = await db.get_profile(uid)
            if new_profile:
                self.profile = new_profile
            new_inv = await db.get_inventory(uid)
            self.inv_map = {i["item_id"]: i["quantity"] for i in new_inv}
            self._update()
            await interaction.response.edit_message(view=self)
        return callback

    async def _on_category(self, interaction: Interaction):
        self.cat_index = int(interaction.data["values"][0])
        self._update()
        await interaction.response.edit_message(view=self)

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your shop!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# /fishing zones layout
# ---------------------------------------------------------------------------

class ZonesLayout(LayoutView):
    _PER_PAGE = 4

    def __init__(self, profile: dict, gear: dict, author_id: int):
        super().__init__(timeout=120)
        self.profile   = profile
        self.gear      = gear
        self.author_id = author_id
        self.page      = 0
        self._update()

    def _accessible(self) -> set[str]:
        lv       = level_from_xp(self.profile["total_xp"])
        prestige = self.profile["prestige"]
        boat_id  = self.gear.get("boat")
        boat_tier = BOATS[boat_id]["zone_access"] if boat_id and boat_id in BOATS else 0
        return {
            zid for zid, z in ZONES.items()
            if lv >= z["unlock_level"]
            and z.get("boat_required", 0) <= boat_tier
            and z.get("prestige_required", 0) <= prestige
        }

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        lv       = level_from_xp(self.profile["total_xp"])
        prestige = self.profile["prestige"]
        boat_id  = self.gear.get("boat")
        boat_tier = BOATS[boat_id]["zone_access"] if boat_id and boat_id in BOATS else 0
        boat_names = {0: "None", 1: "Rowboat", 2: "Fishing Vessel", 3: "Shadow Galleon"}
        accessible = self._accessible()
        current    = self.profile["zone_id"]

        c = Container(accent_color=Color(0x3498DB))
        c.add_item(TextDisplay(
            f"# 🗺️ Fishing Zones\n"
            f"Lv. **{lv}**  ·  Prestige **{prestige}**  ·  "
            f"Boat: **{boat_names.get(boat_tier, 'None')}**"
        ))

        start = self.page * self._PER_PAGE
        chunk = ZONE_ORDER[start:start + self._PER_PAGE]

        for zone_id in chunk:
            z    = ZONES[zone_id]
            here = "  ← **You are here**" if zone_id == current else ""
            tiers = " / ".join(TIER_LABEL[t] for t in z["weights"] if z["weights"][t] > 0)

            if zone_id in accessible:
                status = "✅ Accessible"
            elif z.get("prestige_required", 0) > prestige:
                status = f"🔒 Prestige {z['prestige_required']} required"
            elif z.get("boat_required", 0) > boat_tier:
                status = f"⛵ Needs {boat_names.get(z['boat_required'], 'a boat')}"
            else:
                status = f"🔒 Level {z['unlock_level']} required"

            if zone_id in accessible and zone_id != current:
                btn = Button(label="Travel Here ▶", style=ButtonStyle.success)
                btn.callback = self._make_travel_cb(zone_id)
            elif zone_id == current:
                btn = Button(label="Current Zone", disabled=True, style=ButtonStyle.secondary)
            else:
                btn = Button(label="Locked", disabled=True, style=ButtonStyle.secondary)

            zone_emoji = e("zone_" + zone_id.removeprefix("zone_"))
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            c.add_item(Section(
                f"{zone_emoji} **{z['name']}**{here}\n"
                f"{status}\n"
                f"{z['desc']}\n"
                f"-# Fish tiers: {tiers}",
                accessory=btn,
            ))

        # Pagination
        total_pages = max(1, (len(ZONE_ORDER) + self._PER_PAGE - 1) // self._PER_PAGE)
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        nav = ActionRow()
        prev = Button(label="◀ Prev", style=ButtonStyle.secondary, disabled=(self.page == 0))
        prev.callback = self._prev
        nav.add_item(prev)
        nav.add_item(Button(
            label=f"{self.page + 1} / {total_pages}", disabled=True, style=ButtonStyle.secondary,
        ))
        nxt = Button(
            label="Next ▶", style=ButtonStyle.secondary,
            disabled=(start + self._PER_PAGE >= len(ZONE_ORDER)),
        )
        nxt.callback = self._next
        nav.add_item(nxt)
        c.add_item(nav)
        return c

    def _make_travel_cb(self, zone_id: str):
        async def callback(interaction: Interaction):
            await db.set_zone(str(interaction.user.id), zone_id)
            self.profile["zone_id"] = zone_id
            self._update()
            await interaction.response.edit_message(view=self)
        return callback

    async def _prev(self, interaction: Interaction):
        self.page -= 1; self._update()
        await interaction.response.edit_message(view=self)

    async def _next(self, interaction: Interaction):
        self.page += 1; self._update()
        await interaction.response.edit_message(view=self)

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your map!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# /fishing inventory layout
# ---------------------------------------------------------------------------

class InventoryLayout(LayoutView):
    _PAGE_SIZE = 8

    def __init__(self, uid: str, profile: dict, gear: dict, inv: list[dict], author_id: int):
        super().__init__(timeout=120)
        self.uid       = uid
        self.author_id = author_id
        self._profile  = profile
        self._gear     = gear
        self._inv      = inv
        self._tab      = "gear"   # "gear" | "bag"
        self._cat      = "all"    # "all" | "equip" | "consumable"
        self._page     = 0
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _filtered(self) -> list[dict]:
        if self._cat == "equip":
            return [r for r in self._inv
                    if GEAR_SLOT.get(r["item_id"]) or r["item_id"] in LURES or r["item_id"] in BAITS]
        if self._cat == "consumable":
            return [r for r in self._inv
                    if r["item_id"] in ALL_CONSUMABLES
                    and r["item_id"] not in LURES and r["item_id"] not in BAITS]
        return list(self._inv)

    def _build(self) -> Container:
        c = Container(accent_color=Color(0x9B59B6))

        # ── Header ────────────────────────────────────────────────────────────
        c.add_item(TextDisplay(
            f"# 🎒 Inventory\n"
            f"Coins: **{self._profile['coins']:,}** {e('gem_legendary')}"
        ))

        # ── Tab switcher ──────────────────────────────────────────────────────
        tab_row = ActionRow()
        g_btn = Button(
            label="⚙️ Gear",
            style=ButtonStyle.primary if self._tab == "gear" else ButtonStyle.secondary,
        )
        g_btn.callback = self._on_gear_tab
        b_btn = Button(
            label=f"📦 Bag ({len(self._inv)})",
            style=ButtonStyle.primary if self._tab == "bag" else ButtonStyle.secondary,
        )
        b_btn.callback = self._on_bag_tab
        tab_row.add_item(g_btn)
        tab_row.add_item(b_btn)
        c.add_item(tab_row)
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        if self._tab == "gear":
            self._add_gear_tab(c)
        else:
            self._add_bag_tab(c)
        return c

    # ── Gear tab ──────────────────────────────────────────────────────────────

    def _add_gear_tab(self, c: Container):
        SLOTS = [
            ("rod",        "Rod"),
            ("reel",       "Reel"),
            ("line",       "Line"),
            ("hook",       "Hook"),
            ("tackle_box", "Tackle Box"),
            ("vest",       "Vest"),
            ("boat",       "Boat"),
            ("lure",       "Lure"),
            ("bait",       "Bait"),
        ]
        lines = []
        for slot, label in SLOTS:
            iid = self._gear.get(slot)
            if iid:
                d = ALL_GEAR.get(iid) or ALL_CONSUMABLES.get(iid, {})
                lines.append(f"{e(iid)} **{d.get('name', iid)}** — *{label}*")
            else:
                lines.append(f"▫️ *{label}* — empty")
        c.add_item(TextDisplay("\n".join(lines)))

    # ── Bag tab ───────────────────────────────────────────────────────────────

    def _add_bag_tab(self, c: Container):
        if not self._inv:
            c.add_item(TextDisplay("### 📦 Bag\n*Empty — visit `/fishing shop`!*"))
            return

        # Category filter select
        cat_label = {"all": "All Items", "equip": "Equipment", "consumable": "Consumables"}
        cat_sel = Select(
            placeholder=f"Filter: {cat_label[self._cat]}",
            options=[
                discord.SelectOption(
                    label="All Items", value="all", default=(self._cat == "all"),
                ),
                discord.SelectOption(
                    label="Equipment", value="equip", default=(self._cat == "equip"),
                    description="Rods, reels, lures, bait…",
                ),
                discord.SelectOption(
                    label="Consumables", value="consumable", default=(self._cat == "consumable"),
                    description="Buffs, tickets…",
                ),
            ],
        )
        cat_sel.callback = self._on_category
        c.add_item(ActionRow(cat_sel))

        # Page slice
        filtered  = self._filtered()
        total_pg  = max(1, (len(filtered) + self._PAGE_SIZE - 1) // self._PAGE_SIZE)
        page      = min(self._page, total_pg - 1)
        start     = page * self._PAGE_SIZE
        page_rows = filtered[start:start + self._PAGE_SIZE]

        if page_rows:
            lines = []
            for row in page_rows:
                iid = row["item_id"]
                d   = ALL_GEAR.get(iid) or ALL_CONSUMABLES.get(iid, {})
                line = f"{e(iid)} **{d.get('name', iid)}** ×{row['quantity']}"
                if d.get("desc"):
                    line += f"\n-# {d['desc']}"
                lines.append(line)
            c.add_item(TextDisplay("\n".join(lines)))
        else:
            c.add_item(TextDisplay("*No items in this category.*"))

        # Pagination nav
        if total_pg > 1:
            nav = ActionRow()
            prev_btn = Button(
                label="◀", style=ButtonStyle.secondary, disabled=(page == 0),
            )
            prev_btn.callback = self._on_prev
            pg_lbl = Button(
                label=f"Page {page + 1}/{total_pg}", style=ButtonStyle.secondary, disabled=True,
            )
            next_btn = Button(
                label="▶", style=ButtonStyle.secondary, disabled=(page >= total_pg - 1),
            )
            next_btn.callback = self._on_next
            nav.add_item(prev_btn)
            nav.add_item(pg_lbl)
            nav.add_item(next_btn)
            c.add_item(nav)

        # Equip dropdown — always shows all equippable items, regardless of filter
        equippable = [
            row for row in self._inv
            if GEAR_SLOT.get(row["item_id"]) or row["item_id"] in LURES or row["item_id"] in BAITS
        ]
        if equippable:
            options = []
            for row in equippable[:25]:
                iid = row["item_id"]
                d   = ALL_GEAR.get(iid) or ALL_CONSUMABLES.get(iid, {})
                slot_name = GEAR_SLOT.get(iid) or ("lure" if iid in LURES else "bait")
                try:
                    emoji = discord.PartialEmoji.from_str(e(iid)) if e(iid) else None
                except Exception:
                    emoji = None
                options.append(discord.SelectOption(
                    label=d.get("name", iid)[:100],
                    value=iid,
                    description=f"→ {slot_name} slot  ·  ×{row['quantity']}",
                    emoji=emoji,
                ))
            eq_sel = Select(placeholder="⚙️ Equip an item…", options=options)
            eq_sel.callback = self._equip_cb
            c.add_item(ActionRow(eq_sel))

    # ── Callbacks ─────────────────────────────────────────────────────────────

    async def _on_gear_tab(self, interaction: Interaction):
        self._tab = "gear"
        self._update()
        await interaction.response.edit_message(view=self)

    async def _on_bag_tab(self, interaction: Interaction):
        self._tab = "bag"
        self._update()
        await interaction.response.edit_message(view=self)

    async def _on_category(self, interaction: Interaction):
        self._cat  = interaction.data["values"][0]
        self._page = 0
        self._update()
        await interaction.response.edit_message(view=self)

    async def _on_prev(self, interaction: Interaction):
        self._page = max(0, self._page - 1)
        self._update()
        await interaction.response.edit_message(view=self)

    async def _on_next(self, interaction: Interaction):
        self._page += 1
        self._update()
        await interaction.response.edit_message(view=self)

    async def _equip_cb(self, interaction: Interaction):
        iid  = interaction.data["values"][0]
        slot = GEAR_SLOT.get(iid) or ("lure" if iid in LURES else "bait")
        await db.set_equipment_slot(self.uid, slot, iid)
        self._gear = await db.get_equipment(self.uid)
        self._inv  = await db.get_inventory(self.uid)
        self._update()
        d = ALL_GEAR.get(iid) or ALL_CONSUMABLES.get(iid, {})
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(
            f"{e(iid)} **{d.get('name', iid)}** equipped to **{slot}** slot.",
            ephemeral=True,
        )

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your bag!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# /fishing codex layout  (interactive)
# ---------------------------------------------------------------------------

_TIERS = ["common", "uncommon", "rare", "epic", "legendary", "mythic"]


class CodexLayout(LayoutView):
    def __init__(self, codex: dict, author_id: int):
        super().__init__(timeout=180)
        self.codex         = codex
        self.author_id     = author_id
        self.sel_tier      = "common"
        self.sel_fish: str | None = None
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        t         = self.sel_tier
        c         = Container(accent_color=Color(TIER_COLOR[t]))
        tier_fish = {fid: fd for fid, fd in FISH.items() if fd["tier"] == t}
        disc_tier = sum(1 for fid in tier_fish if fid in self.codex)
        total_disc = len(self.codex)

        # ── Header ──────────────────────────────────────────────────────────
        c.add_item(TextDisplay(
            f"# {e(TIER_GEM[t])} {TIER_LABEL[t]} Codex\n"
            f"Tier: **{disc_tier}/{len(tier_fish)}** discovered  ·  Total: **{total_disc}/60**"
        ))

        # ── Tier selector ───────────────────────────────────────────────────
        tier_row = ActionRow()
        tier_sel = Select(
            placeholder=f"Tier: {TIER_LABEL[t]}",
            options=[
                discord.SelectOption(
                    label=TIER_LABEL[tt],
                    value=tt,
                    default=(tt == t),
                    description=(
                        f"{sum(1 for fid in FISH if FISH[fid]['tier']==tt and fid in self.codex)}"
                        f"/{sum(1 for fid in FISH if FISH[fid]['tier']==tt)} discovered"
                    ),
                )
                for tt in _TIERS
            ],
        )
        tier_sel.callback = self._on_tier
        tier_row.add_item(tier_sel)
        c.add_item(tier_row)
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # ── Fish grid: every fish is a button (discovered = clickable, else ???) ──
        fish_list = list(tier_fish.items())
        for i in range(0, len(fish_list), 5):
            row = ActionRow()
            for fid, fd in fish_list[i:i + 5]:
                if fid in self.codex:
                    btn = Button(
                        label=fd["name"][:80],
                        emoji=discord.PartialEmoji.from_str(e(fid)) if e(fid) else None,
                        style=ButtonStyle.primary if fid == self.sel_fish else ButtonStyle.secondary,
                    )
                    btn.callback = self._make_fish_cb(fid)
                else:
                    btn = Button(label="???", style=ButtonStyle.secondary, disabled=True)
                row.add_item(btn)
            c.add_item(row)

        # ── Detail panel for selected fish ──────────────────────────────────
        if self.sel_fish and self.sel_fish in self.codex:
            fid   = self.sel_fish
            fd    = FISH[fid]
            entry = self.codex[fid]
            zones = _fish_zones(fid)
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            detail_btn = Button(
                label=TIER_LABEL[fd["tier"]], disabled=True, style=TIER_STYLE[fd["tier"]],
            )
            c.add_item(Section(
                f"**{fd['name']}**\n"
                f"Caught: **{entry['total_caught']}×**  ·  Best: **{entry['best_weight']:.2f} kg**\n"
                f"Weight range: {fd['weight'][0]}–{fd['weight'][1]} kg\n"
                f"XP: {fd['xp'][0]}–{fd['xp'][1]}  ·  "
                f"Coins: {fd['sell'][0]}–{fd['sell'][1]}\n"
                f"-# Found in: {', '.join(zones) if zones else 'Unknown'}",
                accessory=detail_btn,
            ))

        return c

    async def _on_tier(self, interaction: Interaction):
        self.sel_tier = interaction.data["values"][0]
        self.sel_fish = None
        self._update()
        await interaction.response.edit_message(view=self)

    def _make_fish_cb(self, fish_id: str):
        async def callback(interaction: Interaction):
            # Toggle: clicking the same fish again deselects it
            self.sel_fish = None if self.sel_fish == fish_id else fish_id
            self._update()
            await interaction.response.edit_message(view=self)
        return callback

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your codex!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# /fishing leaderboard layout
# ---------------------------------------------------------------------------

class FishLeaderboardLayout(LayoutView):
    _PER_PAGE = 8

    def __init__(self, rows: list[dict], sort: str, guild: discord.Guild, author_id: int):
        super().__init__(timeout=120)
        self.rows      = rows
        self.sort      = sort
        self.guild     = guild
        self.author_id = author_id
        self.page      = 0
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        labels = {
            "total_xp": "XP", "total_catches": "Catches",
            "coins": "Coins", "prestige": "Prestige",
        }
        c = Container(accent_color=Color(0xF1C40F))
        c.add_item(TextDisplay(f"# 🏆 Fishing Leaderboard — {labels.get(self.sort, 'XP')}"))

        start   = self.page * self._PER_PAGE
        visible = self.rows[start:start + self._PER_PAGE]
        medals  = ["🥇", "🥈", "🥉"]

        if not visible:
            c.add_item(TextDisplay("*No data yet!*"))
        else:
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            for i, row in enumerate(visible):
                rank   = start + i + 1
                medal  = medals[i] if (rank <= 3) else f"#{rank}"
                _guild = self.guild
                member = _guild.get_member(int(row["user_id"])) if _guild is not None else None
                name   = member.display_name if member else f"User {row['user_id']}"
                lv  = level_from_xp(row["total_xp"])
                if self.sort == "total_xp":
                    val = f"P{row['prestige']}  Lv. {lv}"
                else:
                    val = f"{row[self.sort]:,}"
                badge = Button(
                    label=val, disabled=True,
                    style=ButtonStyle.primary if rank <= 3 else ButtonStyle.secondary,
                )
                c.add_item(Section(
                    f"{medal}  **{name}**\nLv. {lv}  ·  Prestige {row['prestige']}",
                    accessory=badge,
                ))

        total_pages = max(1, (len(self.rows) + self._PER_PAGE - 1) // self._PER_PAGE)
        if total_pages > 1:
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            nav = ActionRow()
            prev = Button(label="◀", style=ButtonStyle.secondary, disabled=(self.page == 0))
            prev.callback = self._prev
            nav.add_item(prev)
            nav.add_item(Button(
                label=f"{self.page + 1}/{total_pages}", disabled=True, style=ButtonStyle.secondary,
            ))
            nxt = Button(
                label="▶", style=ButtonStyle.secondary,
                disabled=(self.page >= total_pages - 1),
            )
            nxt.callback = self._next
            nav.add_item(nxt)
            c.add_item(nav)
        return c

    async def _prev(self, interaction: Interaction):
        self.page -= 1; self._update()
        await interaction.response.edit_message(view=self)

    async def _next(self, interaction: Interaction):
        self.page += 1; self._update()
        await interaction.response.edit_message(view=self)


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Quest helpers
# ---------------------------------------------------------------------------

def _today() -> str:
    return date.today().isoformat()


def _crew_level(crew_xp: int) -> int:
    for lv in range(CREW_MAX_LEVEL, 0, -1):
        if crew_xp >= CREW_XP_TABLE[lv]:
            return lv
    return 1


def _crew_bonuses(crew_level: int) -> dict:
    xp_bonus   = 0.0
    coin_bonus = 0.0
    rare_bonus = 0.0
    if crew_level >= 3:  xp_bonus   += 0.05
    if crew_level >= 7:  coin_bonus += 0.05
    if crew_level >= 10: xp_bonus   += 0.05; coin_bonus += 0.05
    if crew_level >= 13: rare_bonus += 0.05
    if crew_level >= 18: rare_bonus += 0.10
    return {"xp": xp_bonus, "coins": coin_bonus, "rare": rare_bonus}


BOSS_ATTACK_COOLDOWN = 20  # seconds between attacks per player
_boss_attack_cd: dict[tuple[str, str], float] = {}


def _boss_damage(gear: dict, prestige: int) -> int:
    rod_tier  = RODS.get(gear.get("rod") or "rod_driftwood", RODS["rod_driftwood"])["tier"]
    hook_tier = HOOKS.get(gear.get("hook") or "hook_basic", HOOKS["hook_basic"])["tier"]
    base = (rod_tier * BOSS_BASE_DAMAGE["rod"]
            + hook_tier * BOSS_BASE_DAMAGE["hook"]
            + prestige  * BOSS_BASE_DAMAGE["prestige"])
    return base + random.randint(*BOSS_BASE_DAMAGE["random"])


# ---------------------------------------------------------------------------
# Expedition Layout
# ---------------------------------------------------------------------------

class ExpeditionLayout(LayoutView):
    def __init__(self, profile: dict, expedition: dict | None, author_id: int, cog=None):
        super().__init__(timeout=120)
        self.author_id  = author_id
        self.profile    = profile
        self.expedition = expedition
        self.cog        = cog
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        c = Container(accent_color=Color(0x1ABC9C))
        c.add_item(TextDisplay("# ⚓ Expedition Dock"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        boat_id   = self.profile.get("boat") or self.profile.get("equipped_boat")
        boat_tier = 0
        # boat is in equipment, not profile — passed via profile dict workaround
        equipped_boat = self.profile.get("_boat")
        if equipped_boat and equipped_boat in BOSSES.__class__.__mro__:
            pass
        from .constants import BOATS as _BOATS
        if equipped_boat and equipped_boat in _BOATS:
            boat_tier = _BOATS[equipped_boat]["zone_access"]

        now = time.time()

        if self.expedition and not self.expedition["collected"]:
            exp_end = self.expedition["ends_at"]
            route   = EXPEDITION_ROUTES.get(self.expedition["route_id"], {})
            dur     = route.get("durations", {}).get(self.expedition["duration_key"], {})
            if now < exp_end:
                remaining = exp_end - now
                h, rem = divmod(int(remaining), 3600)
                m, s   = divmod(rem, 60)
                c.add_item(TextDisplay(
                    f"### 🌊 {route.get('name', 'Expedition')} in Progress\n"
                    f"{dur.get('label','?')} route · Returns in **{h}h {m}m {s}s**"
                ))
                eta_btn = Button(label="At Sea…", disabled=True, style=ButtonStyle.primary)
                c.add_item(Section(route.get("desc", ""), accessory=eta_btn))
            else:
                c.add_item(TextDisplay(
                    f"### ✅ {route.get('name', 'Expedition')} Complete!\n"
                    f"Your crew is waiting at the dock with the haul."
                ))
                collect_btn = Button(label="⚓ Collect Haul", style=ButtonStyle.success)
                collect_btn.callback = self._collect
                c.add_item(Section("Tap to collect your rewards.", accessory=collect_btn))
            return c

        # Show route selector
        c.add_item(TextDisplay("Choose a route and send your boat on an expedition.\nYou can't fish while your boat is away."))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        for route_id, route in EXPEDITION_ROUTES.items():
            req = route["boat_required"]
            locked = boat_tier < req
            for dur_key, dur in route["durations"].items():
                label = f"{route['name']} · {dur['label']}"
                if locked:
                    btn = Button(label=f"🔒 Boat Tier {req} required", disabled=True, style=ButtonStyle.secondary)
                else:
                    btn = Button(label=f"⚓ Set Sail · {dur['label']}", style=ButtonStyle.primary)
                    btn.callback = self._make_sail_cb(route_id, dur_key, dur["seconds"])
                c.add_item(Section(
                    f"**{route['name']}** — {dur['label']}\n"
                    f"~{dur['coins'][0]:,}–{dur['coins'][1]:,} coins · "
                    f"{dur['fish_count'][0]}–{dur['fish_count'][1]} fish\n"
                    f"-# {route['desc']}",
                    accessory=btn,
                ))
        return c

    def _make_sail_cb(self, route_id: str, dur_key: str, seconds: int):
        async def callback(interaction: Interaction):
            uid = str(interaction.user.id)
            await db.start_expedition(uid, route_id, dur_key, seconds)
            self.expedition = await db.get_expedition(uid)
            self._update()
            await interaction.response.edit_message(view=self)
        return callback

    async def _collect(self, interaction: Interaction):
        uid  = str(interaction.user.id)
        exp  = self.expedition
        route = EXPEDITION_ROUTES.get(exp["route_id"], {})
        dur   = route.get("durations", {}).get(exp["duration_key"], {})

        coins_earned = random.randint(*dur.get("coins", (50, 100)))
        xp_earned    = random.randint(*dur.get("xp", (30, 80)))
        fish_count   = random.randint(*dur.get("fish_count", (3, 8)))

        # Roll fish from route zones
        fish_caught: list[str] = []
        tiers_caught: set[str] = set()
        zone_pool = dur.get("zones", list(ZONES.keys()))
        profile   = await db.ensure_profile(uid)
        gear      = await db.get_equipment(uid)
        for _ in range(fish_count):
            zone_id   = random.choice(zone_pool)
            if zone_id not in ZONES:
                continue
            fish_id, tier = roll_fish(zone_id, gear, None, None, None, profile["prestige"])
            await db.update_after_catch(uid, 0, 0, fish_id, random.uniform(*FISH[fish_id]["weight"]), False, zone_id)
            fish_caught.append(FISH[fish_id]["name"])
            tiers_caught.add(tier)

        # Codex tier completion check (expedition fish count toward unlocks too)
        codex_completions: list[dict] = []
        if self.cog and tiers_caught:
            fresh_codex    = await db.get_codex(uid)
            already_earned = await db.get_achievements(uid)
            seen_badges: set[str] = set()
            for t in tiers_caught:
                for comp in await self.cog._check_codex_completion(uid, t, fresh_codex, already_earned):
                    if comp["badge"] not in seen_badges:
                        seen_badges.add(comp["badge"])
                        codex_completions.append(comp)
                        await db.grant_achievement(uid, comp["badge"])
                        await db.grant_codex_reward(uid, comp["coins"], comp["xp"])
                        already_earned.add(comp["badge"])

        # Rare item drop
        bonus_item = None
        drop_pool  = EXPEDITION_RARE_DROPS.get(exp["route_id"], [])
        if drop_pool and random.random() < route.get("rare_item_chance", 0.05):
            bonus_item = random.choice(drop_pool)
            await db.add_item(uid, bonus_item, 1)

        # Award coins + XP
        async with aiosqlite.connect(db.DB_PATH) as _db:
            await _db.execute(
                "UPDATE fishing_profile SET coins=coins+?, total_xp=total_xp+? WHERE user_id=?",
                (coins_earned, xp_earned, uid)
            )
            await _db.commit()

        await db.collect_expedition(uid)
        self.expedition = await db.get_expedition(uid)

        flavour = random.choice(route.get("flavour", ["The crew returns."]))
        from .constants import ALL_CONSUMABLES as _AC
        bonus_line = f"\n🎁 Bonus item: **{_AC.get(bonus_item, {}).get('name', bonus_item)}**!" if bonus_item else ""
        fish_summary = ", ".join(fish_caught[:8]) + ("…" if len(fish_caught) > 8 else "")

        codex_lines = ""
        if codex_completions:
            parts = []
            for comp in codex_completions:
                label = "Full Codex" if comp["tier"] == "full" else f"{comp['tier'].title()} Tier"
                parts.append(f"📖 **{label} Codex Complete!** +{comp['coins']:,} coins · +{comp['xp']:,} XP")
            codex_lines = "\n" + "\n".join(parts)

        c = Container(accent_color=Color(0x1ABC9C))
        c.add_item(TextDisplay(
            f"# ⚓ Haul Collected!\n*{flavour}*"
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay(
            f"**{route['name']}** — {exp['duration_key']}\n\n"
            f"🪙 **{coins_earned:,}** coins\n"
            f"✨ **{xp_earned:,}** XP\n"
            f"🐟 **{fish_count}** fish added to your codex\n"
            f"-# {fish_summary}"
            + bonus_line
            + codex_lines
        ))
        await interaction.response.edit_message(view=_Panel(c))

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your dock!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# Boss Fight Layout  (public — shown in channel, anyone can join)
# ---------------------------------------------------------------------------

class BossFightLayout(LayoutView):
    def __init__(self, fight_id: str, boss_id: str, zone_id: str):
        super().__init__(timeout=None)  # timeout handled by DB expiry
        self.fight_id = fight_id
        self.boss_id  = boss_id
        self.zone_id  = zone_id
        self._update_sync()

    def _update_sync(self):
        self.clear_items()
        self.add_item(self._build_placeholder())

    def _build_placeholder(self) -> Container:
        boss = BOSSES[self.boss_id]
        zone_name = ZONES.get(self.zone_id, {}).get("name", self.zone_id)
        c = Container(accent_color=Color(boss["color"]))
        c.add_item(TextDisplay(
            f"⚠️ **A sea creature has erupted from {zone_name}!**\n"
            f"-# Attack before it escapes! *(expires in {boss['timeout']//60} min)*"
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay(
            f"# {boss['emoji']} {boss['name']}\n"
            f"*{boss['desc']}*"
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        hp_bar = "█" * 20
        c.add_item(TextDisplay(f"HP: [{hp_bar}] {boss['hp']}/{boss['hp']}"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        attack_btn = Button(label="⚔️ Attack!", style=ButtonStyle.danger, custom_id=f"boss:attack:{self.fight_id}")
        attack_btn.callback = self._attack
        c.add_item(Section("Grab your rod — strike the creature!", accessory=attack_btn))
        return c

    async def _rebuild(self, fight: dict) -> Container:
        boss   = BOSSES[self.boss_id]
        hp_max = fight["hp_max"]
        hp_cur = fight["hp_current"]
        pct    = hp_cur / hp_max if hp_max else 0
        filled = int(pct * 20)
        hp_bar = "█" * filled + "░" * (20 - filled)
        color  = boss["color"] if hp_cur > 0 else 0x555555

        c = Container(accent_color=Color(color))
        c.add_item(TextDisplay(
            f"# {boss['emoji']} {boss['name']}\n"
            f"*{boss['desc']}*"
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        if fight["status"] == "defeated":
            parts = await db.get_boss_participants(self.fight_id)
            part_lines = "\n".join(
                f"• <@{p['user_id']}> — {p['damage_dealt']} dmg" for p in parts[:8]
            )
            c.add_item(TextDisplay(
                f"## 💀 Defeated!\n"
                f"HP: [{'░'*20}] 0/{hp_max}\n\n"
                f"**Slayers:**\n{part_lines or 'Nobody?'}"
            ))
        elif fight["status"] == "expired":
            c.add_item(TextDisplay(f"HP: [{hp_bar}] {hp_cur}/{hp_max}\n\n*The creature escaped into the deep…*"))
        else:
            attack = random.choice(boss["attacks"])
            c.add_item(TextDisplay(f"HP: [{hp_bar}] {hp_cur}/{hp_max}\n\n*{attack['flavour']}*"))
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            attack_btn = Button(label="⚔️ Attack!", style=ButtonStyle.danger, custom_id=f"boss:attack:{self.fight_id}")
            attack_btn.callback = self._attack
            c.add_item(Section("Deal damage with your gear!", accessory=attack_btn))
        return c

    async def _attack(self, interaction: Interaction):
        uid = str(interaction.user.id)
        now = time.time()
        cd_key = (self.fight_id, uid)
        last_attack = _boss_attack_cd.get(cd_key, 0)
        remaining = BOSS_ATTACK_COOLDOWN - (now - last_attack)
        if remaining > 0:
            await interaction.response.send_message(
                f"You're still recovering! Attack again in **{int(remaining) + 1}s**.",
                ephemeral=True,
            )
            return
        _boss_attack_cd[cd_key] = now

        # Acknowledge immediately to prevent double-ack from concurrent clicks
        await interaction.response.defer()

        profile = await db.ensure_profile(uid)
        gear    = await db.get_equipment(uid)
        damage  = _boss_damage(gear, profile["prestige"])
        fight   = await db.deal_boss_damage(self.fight_id, uid, damage)

        if fight is None:
            await interaction.followup.send("This fight is already over!", ephemeral=True)
            return

        self.clear_items()
        self.add_item(await self._rebuild(fight))
        await interaction.edit_original_response(view=self)

        # boss_damage quest progress (once per fight per player)
        today = _today()
        rows = await db.get_daily_quests(uid, today)
        q_map = {q["id"]: q for q in QUEST_POOL}
        for row in rows:
            if row["completed"]:
                continue
            if q_map.get(row["quest_id"], {}).get("type") == "boss_damage":
                await db.update_quest_progress(uid, today, row["quest_id"], 1)
                fresh = await db.get_daily_quests(uid, today)
                for fr in fresh:
                    if fr["quest_id"] == row["quest_id"] and fr["progress"] >= 1 and not fr["completed"]:
                        await db.mark_quest_complete(uid, today, row["quest_id"])

        if fight["status"] == "defeated":
            await self._award_loot(interaction, fight)

    async def _award_loot(self, interaction: Interaction, fight: dict):
        boss  = BOSSES[self.boss_id]
        parts = await db.get_boss_participants(self.fight_id)
        loot  = boss["loot"]

        for p in parts:
            uid          = p["user_id"]
            share_pct    = p["damage_dealt"] / max(fight["hp_max"], 1)
            coins_earned = int(random.randint(*loot["coins"]) * max(0.3, share_pct))
            xp_earned    = int(random.randint(*loot["xp"])    * max(0.3, share_pct))
            async with aiosqlite.connect(db.DB_PATH) as _db:
                await _db.execute(
                    "UPDATE fishing_profile SET coins=coins+?, total_xp=total_xp+? WHERE user_id=?",
                    (coins_earned, xp_earned, uid)
                )
                await _db.commit()
            if loot["bonus_items"] and random.random() < 0.4:
                await db.add_item(uid, random.choice(loot["bonus_items"]), 1)
            await db.grant_achievement(uid, "badge_boss_slayer")

            # boss_kill quest progress
            today = _today()
            rows = await db.get_daily_quests(uid, today)
            q_map = {q["id"]: q for q in QUEST_POOL}
            for row in rows:
                if row["completed"]:
                    continue
                if q_map.get(row["quest_id"], {}).get("type") == "boss_kill":
                    await db.update_quest_progress(uid, today, row["quest_id"], 1)
                    fresh = await db.get_daily_quests(uid, today)
                    for fr in fresh:
                        if fr["quest_id"] == row["quest_id"] and fr["progress"] >= 1 and not fr["completed"]:
                            await db.mark_quest_complete(uid, today, row["quest_id"])

        # Solo bonus badge
        if len(parts) == 1:
            await db.grant_achievement(parts[0]["user_id"], "badge_solo_boss")

        try:
            await interaction.followup.send(
                f"## 💀 {boss['emoji']} {boss['name']} defeated!\n"
                f"Loot distributed to {len(parts)} angler(s). Check your inventory!",
            )
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Crew Layout
# ---------------------------------------------------------------------------

class CrewLayout(LayoutView):
    def __init__(self, crew: dict | None, members: list[dict], author_id: int, author_name: str):
        super().__init__(timeout=120)
        self.author_id   = author_id
        self.author_name = author_name
        self.add_item(self._build(crew, members))

    def _build(self, crew: dict | None, members: list[dict]) -> Container:
        if not crew:
            c = Container(accent_color=Color(0xE67E22))
            c.add_item(TextDisplay(
                "# 🏴‍☠️ Fishing Crews\n"
                "You're not in a crew yet.\n\n"
                "Use `/fishing crew create <name>` to found your own,\n"
                "or `/fishing crew join <name>` to join an existing one."
            ))
            return c

        lv    = _crew_level(crew["crew_xp"])
        xp_in = crew["crew_xp"] - CREW_XP_TABLE[lv]
        xp_nxt= CREW_XP_TABLE[lv + 1] - CREW_XP_TABLE[lv] if lv < CREW_MAX_LEVEL else 0
        bar   = _xp_bar(xp_in, xp_nxt, 16) if xp_nxt else "█" * 16

        c = Container(accent_color=Color(0xE67E22))
        lv_btn = Button(label=f"Crew Lv. {lv}", disabled=True, style=ButtonStyle.primary)
        c.add_item(Section(
            f"# 🏴‍☠️ {crew['name']}\n"
            f"Level **{lv}** · {crew['crew_xp']:,} XP\n"
            f"[{bar}] → Lv. {lv+1}" if lv < CREW_MAX_LEVEL else f"# 🏴‍☠️ {crew['name']}\nLevel **MAX**",
            accessory=lv_btn,
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Members
        member_lines = [f"**Members** ({len(members)}/{CREW_MAX_MEMBERS})"]
        for m in members[:10]:
            captain_star = "⭐ " if m["user_id"] == crew["captain_id"] else ""
            member_lines.append(f"{captain_star}<@{m['user_id']}> — {m['contribution_xp']:,} XP contributed")
        c.add_item(TextDisplay("\n".join(member_lines)))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Active perks
        active_perks = [desc for req_lv, desc in CREW_PERKS.items() if lv >= req_lv]
        next_perk    = next(((req_lv, desc) for req_lv, desc in CREW_PERKS.items() if lv < req_lv), None)
        perk_text    = "**Active Perks:**\n" + "\n".join(f"✅ {p}" for p in active_perks)
        if next_perk:
            perk_text += f"\n\n🔒 Lv. {next_perk[0]}: {next_perk[1]}"
        c.add_item(TextDisplay(perk_text))
        return c

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your crew panel!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# Daily Quests Layout
# ---------------------------------------------------------------------------

class QuestLayout(LayoutView):
    def __init__(self, quests: list[dict], streak: dict, author_id: int):
        super().__init__(timeout=120)
        self.quests    = quests
        self.streak    = streak
        self.author_id = author_id
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        c = Container(accent_color=Color(0xF39C12))
        streak_val = self.streak.get("current_streak", 0)
        total_done = self.streak.get("total_claimed", 0)
        c.add_item(TextDisplay(
            f"# 📋 Daily Quests\n"
            f"🔥 Streak: **{streak_val}** day{'s' if streak_val != 1 else ''}  ·  "
            f"Total completed: **{total_done}**"
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        quest_map = {q["quest_id"]: q for q in self.quests}
        from .constants import QUEST_POOL as _QP
        qpool_map = {q["id"]: q for q in _QP}

        for qrow in self.quests:
            qid    = qrow["quest_id"]
            qdata  = qpool_map.get(qid, {})
            prog   = qrow["progress"]
            target = qdata.get("target", 1)
            done   = qrow["completed"]
            claimed= qrow["claimed"]

            bar_fill = min(prog, target)
            pct_bar  = "█" * int((bar_fill / target) * 10) + "░" * (10 - int((bar_fill / target) * 10))

            status = "✅ Claimed" if claimed else ("🎁 Claim!" if done else f"[{pct_bar}] {prog}/{target}")
            reward = f"+{qdata.get('reward_coins',0):,} coins · +{qdata.get('reward_xp',0):,} XP"

            if done and not claimed:
                btn = Button(label="🎁 Claim Reward", style=ButtonStyle.success)
                btn.callback = self._make_claim_cb(qid)
            else:
                btn = Button(
                    label="✅ Done" if claimed else "In Progress…",
                    disabled=True,
                    style=ButtonStyle.success if claimed else ButtonStyle.secondary,
                )
            c.add_item(Section(
                f"**{qdata.get('desc', qid)}**\n{status}\n-# {reward}",
                accessory=btn,
            ))

        return c

    def _make_claim_cb(self, quest_id: str):
        async def callback(interaction: Interaction):
            uid   = str(interaction.user.id)
            today = _today()
            ok    = await db.claim_quest_reward(uid, today, quest_id)
            if not ok:
                await interaction.response.send_message("Already claimed or not complete!", ephemeral=True)
                return

            from .constants import QUEST_POOL as _QP
            qdata = next((q for q in _QP if q["id"] == quest_id), {})
            coins = qdata.get("reward_coins", 0)
            xp    = qdata.get("reward_xp", 0)
            async with aiosqlite.connect(db.DB_PATH) as _db:
                await _db.execute(
                    "UPDATE fishing_profile SET coins=coins+?, total_xp=total_xp+? WHERE user_id=?",
                    (coins, xp, uid)
                )
                await _db.commit()

            streak = await db.update_quest_streak(uid, today)
            self.streak["current_streak"] = streak

            # Refresh quest rows
            self.quests = await db.get_daily_quests(uid, today)
            self._update()
            await interaction.response.edit_message(view=self)
        return callback

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("These aren't your quests!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# Enchant layout
# ---------------------------------------------------------------------------

class EnchantLayout(LayoutView):
    """UI for /fishing enchant — slot + tier selector with roll result."""

    def __init__(self, uid: str, enchants: dict, coins: int, author_id: int):
        super().__init__(timeout=120)
        self.uid       = uid
        self.enchants  = enchants
        self.coins     = coins
        self.author_id = author_id
        self.slot      = None
        self.tier_num  = None
        self.result    = None   # "success" | "fail" | "backfire"
        self._update()

    # ── build ──────────────────────────────────────────────────────────────

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        c = Container(accent_color=Color(0x9B59B6))
        c.add_item(TextDisplay("# 🔮 Gear Enchantment"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Current enchants summary
        if self.enchants:
            lines = []
            for slot, enc in self.enchants.items():
                btype = next((b["name"] for b in ENCHANT_BONUS_TYPES if b["id"] == enc["bonus_type"]), enc["bonus_type"])
                label = ENCHANT_TIERS.get(enc["level"], {}).get("label", "?")
                val   = enc["bonus_value"]
                if enc["bonus_type"] == "cd_secs":
                    val_str = f"−{val:.1f}s cooldown"
                else:
                    val_str = f"+{val*100:.1f}%"
                lines.append(f"**{slot.title()}** — {label} {btype} ({val_str})")
            c.add_item(TextDisplay("### Active Enchants\n" + "\n".join(lines)))
        else:
            c.add_item(TextDisplay("### Active Enchants\n*None — enchant a gear slot below.*"))

        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        # Result callout (after a roll)
        if self.result == "success":
            enc = self.enchants.get(self.slot, {})
            btype = next((b["name"] for b in ENCHANT_BONUS_TYPES if b["id"] == enc.get("bonus_type")), "?")
            c.add_item(TextDisplay(f"✅ **Enchantment applied!** {btype} on **{self.slot}**"))
        elif self.result == "fail":
            c.add_item(TextDisplay("❌ **Enchantment failed.** Coins lost — the slot is unchanged."))
        elif self.result == "backfire":
            c.add_item(TextDisplay("💥 **Backfire!** Coins lost and the existing enchant was destroyed."))

        # Slot selector
        slot_row = ActionRow()
        slot_sel = Select(
            placeholder="1. Choose a gear slot…" if not self.slot else f"Slot: {self.slot.title()}",
            options=[
                discord.SelectOption(label=s.title(), value=s, default=(s == self.slot))
                for s in sorted(ENCHANT_SLOTS)
            ],
        )
        slot_sel.callback = self._on_slot
        slot_row.add_item(slot_sel)
        c.add_item(slot_row)

        # Tier selector
        tier_row = ActionRow()
        tier_sel = Select(
            placeholder="2. Choose enchant tier…" if not self.tier_num else f"Tier: {ENCHANT_TIERS[self.tier_num]['label']}",
            options=[
                discord.SelectOption(
                    label=f"{t['label']} — {t['cost']:,} coins  ({int(ENCHANT_SUCCESS_RATE*100)}% success)",
                    value=str(tier_num),
                    default=(tier_num == self.tier_num),
                )
                for tier_num, t in ENCHANT_TIERS.items()
            ],
        )
        tier_sel.callback = self._on_tier
        tier_row.add_item(tier_sel)
        c.add_item(tier_row)

        # Cost + odds summary
        if self.tier_num:
            t    = ENCHANT_TIERS[self.tier_num]
            cost = t["cost"]
            affordable = self.coins >= cost
            odds_text = (
                f"**Cost:** {cost:,} coins  ·  "
                f"✅ {int(ENCHANT_SUCCESS_RATE*100)}%  "
                f"❌ {int(ENCHANT_FAIL_RATE*100)}%  "
                f"💥 {int(ENCHANT_BACKFIRE_RATE*100)}%  "
                f"{'✔ Can afford' if affordable else '✘ Not enough coins'}"
            )
            c.add_item(TextDisplay(odds_text))

        # Enchant button
        btn_row   = ActionRow()
        can_roll  = self.slot and self.tier_num and self.coins >= (ENCHANT_TIERS[self.tier_num]["cost"] if self.tier_num else 0)
        enchant_btn = Button(
            label="🔮 Enchant!",
            style=ButtonStyle.primary if can_roll else ButtonStyle.secondary,
            disabled=not can_roll,
        )
        enchant_btn.callback = self._on_enchant
        btn_row.add_item(enchant_btn)
        c.add_item(btn_row)

        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay(
            f"-# Your coins: **{self.coins:,}**  ·  "
            "Fail = lose coins only  ·  Backfire = lose coins + destroy existing enchant"
        ))
        return c

    # ── callbacks ──────────────────────────────────────────────────────────

    async def _on_slot(self, interaction: Interaction):
        self.slot   = interaction.data["values"][0]
        self.result = None
        self._update()
        await interaction.response.edit_message(view=self)

    async def _on_tier(self, interaction: Interaction):
        self.tier_num = int(interaction.data["values"][0])
        self.result   = None
        self._update()
        await interaction.response.edit_message(view=self)

    async def _on_enchant(self, interaction: Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your enchant panel!", ephemeral=True)
            return
        t    = ENCHANT_TIERS[self.tier_num]
        cost = t["cost"]
        # Deduct coins regardless of outcome
        await db.spend_coins(self.uid, cost)
        self.coins -= cost

        roll = random.random()
        if roll < ENCHANT_SUCCESS_RATE:
            # Success — pick a random bonus type and value
            btype      = random.choice(ENCHANT_BONUS_TYPES)["id"]
            if btype == "cd_secs":
                bval = round(random.uniform(*t["cd_range"]), 2)
            else:
                bval = round(random.uniform(*t["pct_range"]), 4)
            await db_social.set_enchantment(self.uid, self.slot, btype, bval, self.tier_num)
            self.enchants = await db_social.get_enchantments(self.uid)
            self.result   = "success"
        elif roll < ENCHANT_SUCCESS_RATE + ENCHANT_FAIL_RATE:
            # Fail — coins lost, no change to enchant
            self.result = "fail"
        else:
            # Backfire — destroy existing enchant
            await db_social.clear_enchantment(self.uid, self.slot)
            self.enchants = await db_social.get_enchantments(self.uid)
            self.result   = "backfire"

        self._update()
        await interaction.response.edit_message(view=self)

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your enchant panel!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# Hall of Records layout
# ---------------------------------------------------------------------------

class HallOfRecordsLayout(LayoutView):
    """Paginated server records by species."""

    PAGE_SIZE = 8

    def __init__(self, records: list[dict], guild, author_id: int):
        super().__init__(timeout=120)
        self.records   = records
        self.guild     = guild
        self.author_id = author_id
        self.page      = 0
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        total = len(self.records)
        start = self.page * self.PAGE_SIZE
        end   = min(start + self.PAGE_SIZE, total)
        page_recs = self.records[start:end]

        c = Container(accent_color=Color(0xF1C40F))
        c.add_item(TextDisplay("# 🏆 Hall of Records\n*Server-best weight per species.*"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        if page_recs:
            lines = []
            for rec in page_recs:
                fid   = rec["fish_id"]
                fdata = FISH.get(fid, {})
                name  = fdata.get("name", fid)
                tier  = fdata.get("tier", "common")
                gem   = e(TIER_GEM.get(tier, "gem_common"))
                uid_r = rec["user_id"]
                # Resolve display name if possible
                holder_str = f"<@{uid_r}>"
                lines.append(
                    f"{e(fid)} **{name}** {gem}  — "
                    f"**{rec['weight']:,.2f} kg** by {holder_str}"
                )
            c.add_item(TextDisplay("\n".join(lines)))
        else:
            c.add_item(TextDisplay("*No records set yet. Start fishing!*"))

        total_pages = max(1, (total + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        nav = ActionRow()
        prev_btn = Button(
            label="◀ Prev", style=ButtonStyle.secondary, disabled=(self.page == 0),
        )
        prev_btn.callback = self._prev
        nav.add_item(prev_btn)
        nav.add_item(Button(
            label=f"Page {self.page + 1}/{total_pages}", disabled=True, style=ButtonStyle.secondary,
        ))
        next_btn = Button(
            label="Next ▶", style=ButtonStyle.secondary, disabled=(end >= total),
        )
        next_btn.callback = self._next
        nav.add_item(next_btn)
        c.add_item(nav)
        return c

    async def _prev(self, interaction: Interaction):
        self.page -= 1; self._update()
        await interaction.response.edit_message(view=self)

    async def _next(self, interaction: Interaction):
        self.page += 1; self._update()
        await interaction.response.edit_message(view=self)

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your panel!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# Challenge accept view (public buttons)
# ---------------------------------------------------------------------------

class ChallengeAcceptView(discord.ui.View):
    """Public Accept / Decline buttons for an incoming 1v1 challenge."""

    def __init__(
        self, challenge_id: str, challenger_id: int, challenged_id: int,
        stakes: int, cog,
    ):
        super().__init__(timeout=float(CHALLENGE_TIMEOUT))
        self.challenge_id   = challenge_id
        self.challenger_id  = challenger_id
        self.challenged_id  = challenged_id
        self.stakes         = stakes
        self.cog            = cog
        self.resolved       = False

    @discord.ui.button(label="✅ Accept", style=ButtonStyle.success)
    async def accept_btn(self, interaction: Interaction, button: discord.ui.Button):
        if interaction.user.id != self.challenged_id:
            await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
            return
        if self.resolved:
            await interaction.response.send_message("This challenge is already resolved.", ephemeral=True)
            return
        challenged_uid = str(interaction.user.id)
        profile = await db.ensure_profile(challenged_uid)
        if profile["coins"] < self.stakes:
            await interaction.response.send_message(
                f"You need **{self.stakes:,} coins** to accept. You only have **{profile['coins']:,}**.",
                ephemeral=True,
            )
            return
        await db_social.accept_challenge(self.challenge_id, challenged_uid, self.stakes)
        self.resolved = True
        self.accept_btn.disabled  = True
        self.decline_btn.disabled = True
        cid  = self.challenger_id
        sid  = self.challenged_id
        await interaction.response.edit_message(
            content=(
                f"⚔️ Challenge accepted! <@{cid}> vs <@{sid}>\n"
                f"Both players: use `/fish` — your next **{CHALLENGE_CASTS}** casts count. "
                "Highest total weight wins!"
            ),
            view=self,
        )

    @discord.ui.button(label="❌ Decline", style=ButtonStyle.danger)
    async def decline_btn(self, interaction: Interaction, button: discord.ui.Button):
        if interaction.user.id != self.challenged_id and interaction.user.id != self.challenger_id:
            await interaction.response.send_message("You're not part of this challenge.", ephemeral=True)
            return
        if self.resolved:
            await interaction.response.send_message("This challenge is already resolved.", ephemeral=True)
            return
        await db_social.decline_challenge(self.challenge_id, str(self.challenger_id), self.stakes)
        self.resolved = True
        self.accept_btn.disabled  = True
        self.decline_btn.disabled = True
        await interaction.response.edit_message(content="❌ Challenge declined.", view=self)

    async def on_timeout(self):
        self.resolved = True
        self.accept_btn.disabled  = True
        self.decline_btn.disabled = True
        await db_social.decline_challenge(self.challenge_id, str(self.challenger_id), self.stakes)


# ---------------------------------------------------------------------------
# Tournament status layout
# ---------------------------------------------------------------------------

class TournamentLayout(LayoutView):
    """Shows active tournament standings."""

    def __init__(self, tournament: dict, scores: list[dict], guild, author_id: int):
        super().__init__(timeout=120)
        self.tournament = tournament
        self.scores     = scores
        self.guild      = guild
        self.author_id  = author_id
        self.add_item(self._build())

    def _build(self) -> Container:
        t    = self.tournament
        ends = t["ends_at"]
        secs = max(0, int(ends - time.time()))
        hrs  = secs // 3600
        mins = (secs % 3600) // 60
        time_str = f"{hrs}h {mins}m remaining" if hrs else f"{mins}m remaining"

        c = Container(accent_color=Color(0xE74C3C))
        c.add_item(TextDisplay(f"# 🏆 Fishing Tournament\n⏱️ {time_str}"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        if self.scores:
            lines = []
            medals = ["🥇", "🥈", "🥉"]
            for i, row in enumerate(self.scores[:10]):
                medal = medals[i] if i < 3 else f"**{i+1}.**"
                lines.append(f"{medal} <@{row['user_id']}> — **{row['score']:,}** pts")
            c.add_item(TextDisplay("### Standings\n" + "\n".join(lines)))
        else:
            c.add_item(TextDisplay("*No scores yet — cast to get on the board!*"))

        # Points guide
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        pts_lines = "  ".join(
            f"{TIER_LABEL[tier]}: **{pts}** pts"
            for tier, pts in TOURNAMENT_TIER_POINTS.items()
        )
        c.add_item(TextDisplay(f"-# Points per catch: {pts_lines}"))
        return c

    async def interaction_check(self, interaction: Interaction) -> bool:
        return True


# ---------------------------------------------------------------------------
# History layout
# ---------------------------------------------------------------------------

_TIER_ICON = {
    "common": "⬜", "uncommon": "🟩", "rare": "🟦",
    "epic": "🟪", "legendary": "🟨", "mythic": "🟥",
}

class HistoryLayout(LayoutView):
    """Paginated recent-catch history for /fishing history."""

    _PER_PAGE = 5

    def __init__(self, rows: list[dict], author_id: int):
        super().__init__(timeout=120)
        self.rows      = rows
        self.author_id = author_id
        self.page      = 0
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        c = Container(accent_color=Color(0x3498DB))
        c.add_item(TextDisplay("# 📜 Recent Catches"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        if not self.rows:
            c.add_item(TextDisplay("*No catches recorded yet. Go fish!*"))
            return c

        start = self.page * self._PER_PAGE
        page_rows = self.rows[start : start + self._PER_PAGE]

        for row in page_rows:
            fish_data = FISH.get(row["fish_id"], {})
            fish_name = fish_data.get("name", row["fish_id"])
            tier_icon = _TIER_ICON.get(row["tier"], "⬜")
            zone_name = ZONES.get(row["zone_id"], {}).get("name", row["zone_id"])

            if row["escaped"]:
                result = f"💨 *escaped*"
            else:
                result = f"**{row['weight']:.2f} kg**  ·  +{row['xp']:,} XP  ·  +{row['coins']:,} coins"

            # Relative time
            elapsed = time.time() - row["caught_at"]
            if elapsed < 60:
                when = "just now"
            elif elapsed < 3600:
                when = f"{int(elapsed // 60)}m ago"
            elif elapsed < 86400:
                when = f"{int(elapsed // 3600)}h ago"
            else:
                when = f"{int(elapsed // 86400)}d ago"

            c.add_item(TextDisplay(
                f"{tier_icon} **{fish_name}** — {result}\n"
                f"-# {zone_name}  ·  {when}"
            ))

        # Pagination
        total_pages = max(1, (len(self.rows) + self._PER_PAGE - 1) // self._PER_PAGE)
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        nav = ActionRow()
        prev = Button(label="◀ Prev", style=ButtonStyle.secondary, disabled=(self.page == 0))
        prev.callback = self._prev
        nav.add_item(prev)
        nav.add_item(Button(
            label=f"{self.page + 1} / {total_pages}", disabled=True, style=ButtonStyle.secondary,
        ))
        nxt = Button(label="Next ▶", style=ButtonStyle.secondary, disabled=(self.page >= total_pages - 1))
        nxt.callback = self._next
        nav.add_item(nxt)
        c.add_item(nav)
        return c

    async def _prev(self, interaction: Interaction):
        self.page -= 1
        self._update()
        await interaction.response.edit_message(view=self)

    async def _next(self, interaction: Interaction):
        self.page += 1
        self._update()
        await interaction.response.edit_message(view=self)

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your history!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# Repair view
# ---------------------------------------------------------------------------

class _RepairView(LayoutView):
    """Components v2 view for /fishing repair — durability status + confirm button."""

    def __init__(
        self, uid: str, rod_id: str, rod_name: str,
        rod_price: int, current_dur: int, max_dur: int,
        cost: int, coins: int, author_id: int,
    ):
        super().__init__(timeout=60)
        self.uid         = uid
        self.rod_id      = rod_id
        self.rod_name    = rod_name
        self.rod_price   = rod_price
        self.current_dur = current_dur
        self.max_dur     = max_dur
        self.cost        = cost
        self.coins       = coins
        self.author_id   = author_id
        self.done        = False
        self._update()

    def _update(self):
        self.clear_items()
        self.add_item(self._build())

    def _build(self) -> Container:
        bar = _dur_bar(self.current_dur, self.max_dur)
        c = Container(accent_color=Color(0xE67E22))
        c.add_item(TextDisplay("## 🔧 Repair Rod"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay(
            f"**{self.rod_name}**\n"
            f"{bar}  `{self.current_dur}/{self.max_dur}`\n\n"
            f"Repair cost: **{self.cost:,} coins**\n"
            f"Your balance: **{self.coins:,} coins**"
        ))
        if not self.done:
            btn_row = ActionRow()
            btn = Button(
                label=f"Repair for {self.cost:,} coins",
                style=ButtonStyle.primary if self.coins >= self.cost else ButtonStyle.secondary,
                disabled=self.coins < self.cost,
            )
            btn.callback = self._confirm
            btn_row.add_item(btn)
            c.add_item(btn_row)
        return c

    async def _confirm(self, interaction: Interaction):
        await interaction.response.defer()
        ok = await db.repair_rod(self.uid, self.rod_id, self.cost)
        if not ok:
            await interaction.followup.send(
                f"Not enough coins — repair costs **{self.cost:,}**.", ephemeral=True,
            )
            return
        self.coins       -= self.cost
        self.current_dur  = self.max_dur
        self.done         = True
        self.clear_items()
        bar = _dur_bar(self.max_dur, self.max_dur)
        c = Container(accent_color=Color(0x2ECC40))
        c.add_item(TextDisplay(
            f"## ✅ Rod Repaired!\n"
            f"**{self.rod_name}** restored to full durability.\n"
            f"{bar}  `{self.max_dur}/{self.max_dur}`\n\n"
            f"-# {self.cost:,} coins deducted"
        ))
        self.add_item(c)
        await interaction.edit_original_response(view=self)
        self.stop()

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Not your repair panel!", ephemeral=True)
            return False
        return True


# ---------------------------------------------------------------------------
# Fishing Cog
# ---------------------------------------------------------------------------

class FishingCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        await db.init_db()
        self._tournament_tick.start()
        # Re-register active boss fight views so Attack buttons survive restarts
        active_bosses = await db.get_all_active_bosses()
        for fight in active_bosses:
            view = BossFightLayout(fight["boss_fight_id"], fight["boss_id"], fight["zone_id"])
            msg_id = int(fight["message_id"]) if fight.get("message_id") else None
            self.bot.add_view(view, message_id=msg_id)

    def cog_unload(self):
        self._tournament_tick.cancel()

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        """Catch stale boss-fight button clicks (fight ended / bot restarted)."""
        if interaction.type != discord.InteractionType.component:
            return
        cid = (interaction.data or {}).get("custom_id", "")
        if not cid.startswith("boss:attack:"):
            return
        fight_id = cid.split(":", 2)[2]
        fight = await db.get_boss_fight(fight_id)
        if fight is None or fight.get("status") != "active":
            try:
                await interaction.response.send_message(
                    "This boss fight has already ended!", ephemeral=True
                )
            except Exception:
                pass

    # ── Autocomplete callbacks ──────────────────────────────────────────────

    async def _ac_buy(self, interaction: Interaction, current: str) -> list[app_commands.Choice]:
        results = []
        for item_id, data in {**ALL_GEAR, **ALL_CONSUMABLES}.items():
            name  = data["name"]
            price = data.get("price", 0)
            if current.lower() in item_id.lower() or current.lower() in name.lower():
                results.append(app_commands.Choice(
                    name=f"{name} — {price:,} coins"[:100], value=item_id,
                ))
        return results[:25]

    async def _ac_equip(self, interaction: Interaction, current: str) -> list[app_commands.Choice]:
        uid = str(interaction.user.id)
        inv = await db.get_inventory(uid)
        results = []
        for row in inv:
            iid  = row["item_id"]
            data = ALL_GEAR.get(iid) or ALL_CONSUMABLES.get(iid, {})
            name = data.get("name", iid)
            slot = GEAR_SLOT.get(iid) or ("lure" if iid in LURES else "bait" if iid in BAITS else None)
            if not slot:
                continue
            if current.lower() in iid.lower() or current.lower() in name.lower():
                results.append(app_commands.Choice(name=f"{name} ({slot})"[:100], value=iid))
        return results[:25]

    async def _ac_use(self, interaction: Interaction, current: str) -> list[app_commands.Choice]:
        uid = str(interaction.user.id)
        inv = await db.get_inventory(uid)
        results = []
        for row in inv:
            iid  = row["item_id"]
            data = ALL_CONSUMABLES.get(iid, {})
            if "duration" not in data:
                continue
            name = data["name"]
            if current.lower() in iid.lower() or current.lower() in name.lower():
                results.append(app_commands.Choice(
                    name=f"{name} (×{row['quantity']})"[:100], value=iid,
                ))
        return results[:25]

    async def _ac_title(self, interaction: Interaction, current: str) -> list[app_commands.Choice]:
        uid    = str(interaction.user.id)
        earned = await db.get_achievements(uid)
        results = []
        for tid, tdata in TITLES.items():
            if tid not in earned:
                continue
            name = tdata["name"]
            if current.lower() in tid.lower() or current.lower() in name.lower():
                results.append(app_commands.Choice(name=name[:100], value=tid))
        return results[:25]

    # ── /fish ──────────────────────────────────────────────────────────────

    @app_commands.command(name="fish", description="🎣 Cast your line and see what you catch!")
    async def fish(self, interaction: Interaction):
        uid = str(interaction.user.id)

        # Load data needed for cooldown check before deferring so we can send
        # an ephemeral cooldown message via response.send_message (followup.send
        # with ephemeral=True is unreliable when the defer was non-ephemeral).
        profile   = await db.ensure_profile(uid)
        gear      = await db.get_equipment(uid)
        enchants  = await db_social.get_enchantments(uid)

        reel_data = REELS.get(gear["reel"] or "reel_basic", REELS["reel_basic"])
        cooldown  = reel_data["cooldown"]
        if gear.get("lure") == "lure_frenzy":
            cooldown -= LURES["lure_frenzy"]["cd_reduction"]
        # Prestige reduction
        cooldown -= profile["prestige"]
        # Enchant cd_secs reduction
        cd_ench = sum(v["bonus_value"] for v in enchants.values() if v["bonus_type"] == "cd_secs")
        cooldown  = max(5, cooldown - cd_ench)
        remaining = cooldown - (time.time() - profile["last_fished"])

        if remaining > 0:
            c = Container(accent_color=Color(0xFF6B6B))
            c.add_item(TextDisplay("## ⏱️ Not Yet!"))
            c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
            c.add_item(Section(
                "Your line is still settling…",
                accessory=Button(
                    label=f"{remaining:.0f}s remaining", disabled=True, style=ButtonStyle.secondary,
                ),
            ))
            await interaction.response.send_message(view=_Panel(c), ephemeral=True)
            return

        await interaction.response.defer()

        zone_id   = profile["zone_id"]
        zone      = ZONES[zone_id]
        boat_id   = gear.get("boat")
        boat_tier = BOATS[boat_id]["zone_access"] if boat_id and boat_id in BOATS else 0

        if zone.get("boat_required", 0) > boat_tier:
            await interaction.followup.send(
                f"You need a better boat for **{zone['name']}**!", ephemeral=True,
            )
            return
        if zone.get("prestige_required", 0) > profile["prestige"]:
            await interaction.followup.send(
                f"**{zone['name']}** requires Prestige {zone['prestige_required']}!", ephemeral=True,
            )
            return

        # Sanity check: if somehow a player is in a zone they're underlevelled for
        # (e.g. after a prestige reset), move them back to Novice Pond and continue the cast there.
        current_level = level_from_xp(profile["total_xp"])
        if current_level < zone.get("unlock_level", 1):
            bad_zone_name = zone["name"]
            await db.set_zone(uid, "zone_novice_pond")
            zone_id = "zone_novice_pond"
            zone    = ZONES[zone_id]
            await interaction.followup.send(
                f"⚠️ You're under the level requirement for **{bad_zone_name}** — "
                f"moved back to **Novice Pond**. Use `/fishing zones` to travel.",
                ephemeral=True,
            )

        buff_row  = await db.get_active_buff(uid)
        buff_data = ALL_CONSUMABLES.get(buff_row["buff_id"]) if buff_row else None

        bait_id = gear.get("bait")
        if bait_id:
            ok = await db.remove_item(uid, bait_id, 1)
            if not ok:
                bait_id = None
                await db.set_equipment_slot(uid, "bait", None)
                gear["bait"] = None

        fish_id, tier = roll_fish(
            zone_id, gear, bait_id, gear.get("lure"), buff_data,
            profile["prestige"], enchants=enchants,
        )
        xp, coins, weight, escaped = calculate_catch(
            fish_id, gear, gear.get("lure"), buff_data, profile["prestige"],
            enchants=enchants,
        )

        # Rod durability ─────────────────────────────────────────────────────
        rod_id  = gear.get("rod") or "rod_driftwood"
        rod_def = RODS.get(rod_id) or ALL_GEAR.get(rod_id) or {}
        max_dur = rod_def.get("max_dur", 40)
        dur_row = await db.ensure_rod_durability(uid, rod_id, max_dur)
        rod_broken = dur_row["current_dur"] == 0
        # Broken rod: strip the rod's xp multiplier (treat it like a bare stick)
        if rod_broken and not escaped:
            rod_mult = rod_def.get("xp_mult", 1.0) or 1.0
            if rod_mult > 1.0:
                xp = int(xp / rod_mult)
        # Drain durability (escapes always cost 1 regardless of tier)
        drain   = DURABILITY_LOSS_ESCAPED if escaped else DURABILITY_LOSS.get(tier, 1)
        new_dur = await db.drain_rod_durability(uid, rod_id, drain)

        # Fish of the Day multiplier
        today_fish  = await db_social.get_or_set_daily_bonus_fish(date.today().isoformat())
        daily_bonus = (fish_id == today_fish) and not escaped
        if daily_bonus:
            xp    = int(xp    * DAILY_BONUS_MULT)
            coins = int(coins * DAILY_BONUS_MULT)

        # Night fishing bonus ─────────────────────────────────────────────────
        utc_hour = datetime.now(timezone.utc).hour
        is_night = utc_hour in NIGHT_HOURS
        if is_night and not escaped:
            xp    = int(xp    * NIGHT_BONUS_MULT)
            coins = int(coins * NIGHT_BONUS_MULT)

        # Weather modifiers ───────────────────────────────────────────────────
        weather_data = None
        if interaction.guild:
            gid         = str(interaction.guild.id)
            weather_row = await db_social.get_weather(gid)
            if weather_row is None:
                w_id     = random.choice(list(WEATHER_STATES.keys()))
                min_dur, max_dur_w = WEATHER_DURATION_SECS
                duration = random.randint(min_dur, max_dur_w)
                weather_row = await db_social.set_weather(gid, w_id, duration)
            weather_data = WEATHER_STATES.get(weather_row["weather_id"])
            if weather_data and not escaped:
                xp     = int(xp     * weather_data["xp_mult"])
                coins  = int(coins  * weather_data["coin_mult"])
                weight = round(weight * weather_data["weight_mult"], 2)

        # Prestige bonus ──────────────────────────────────────────────────────
        if not escaped and profile["prestige"] > 0:
            p = profile["prestige"]
            xp    = int(xp    * (1.0 + p * PRESTIGE_XP_BONUS_PCT))
            coins = int(coins * (1.0 + p * PRESTIGE_COIN_BONUS_PCT))

        # Equipped title bonus ────────────────────────────────────────────────
        if not escaped and profile.get("title"):
            title_bonus = TITLES.get(profile["title"], {}).get("bonus", {})
            if title_bonus:
                xp    = int(xp    * (1.0 + title_bonus.get("xp_pct",   0.0)))
                coins = int(coins * (1.0 + title_bonus.get("coin_pct", 0.0)))

        old_entry = await db.get_codex_entry(uid, fish_id)
        is_new    = (old_entry is None) and (not escaped)

        # Compute scaled escape penalty before the profile is updated
        if escaped:
            flat_floor     = ESCAPE_COIN_PENALTY.get(tier, 5)
            escape_penalty = max(flat_floor, int(profile["coins"] * ESCAPE_PENALTY_PCT))
        else:
            escape_penalty = 0

        old_level = level_from_xp(profile["total_xp"])
        profile   = await db.update_after_catch(
            uid, xp, coins, fish_id, weight, escaped, zone_id,
            escape_penalty=escape_penalty,
        )
        new_level = level_from_xp(profile["total_xp"])
        leveled_up = new_level > old_level

        record_broken = False
        if not escaped:
            record_broken = await db.check_and_update_record(uid, fish_id, weight)

        new_badges = await self._check_achievements(uid, profile, fish_id, tier, escaped, weight, zone_id)
        await self._post_catch_side_effects(uid, tier, weight, zone_id, escaped)

        # Crew Wars weekly XP tracking
        crew = await db.get_crew_by_member(uid)
        if crew and not escaped:
            week_key = date.today().strftime("%Y-W%W")
            await db_social.add_crew_weekly_xp(crew["crew_id"], uid, xp, week_key)

        # Tournament score tracking
        if interaction.guild and not escaped:
            tournament = await db_social.get_active_tournament(str(interaction.guild.id))
            if tournament:
                pts = TOURNAMENT_TIER_POINTS.get(tier, 0)
                if pts:
                    await db_social.add_tournament_score(tournament["tournament_id"], uid, pts)

        # Challenge cast tracking
        challenge_cast_num = 0
        await db_social.expire_challenges()
        active_challenge = await db_social.get_active_challenge_for(uid)
        if active_challenge and not escaped:
            casts = await db_social.get_challenge_casts(active_challenge["challenge_id"])
            my_casts = [c for c in casts if c["user_id"] == uid]
            if len(my_casts) < CHALLENGE_CASTS:
                cast_num = len(my_casts) + 1
                await db_social.add_challenge_cast(
                    active_challenge["challenge_id"], uid, cast_num,
                    fish_id, weight, escaped,
                )
                challenge_cast_num = cast_num
                # Check if both players finished
                fresh_casts = await db_social.get_challenge_casts(active_challenge["challenge_id"])
                p1_id   = active_challenge["challenger_id"]
                p2_id   = active_challenge["challenged_id"]
                p1_done = [c for c in fresh_casts if c["user_id"] == p1_id]
                p2_done = [c for c in fresh_casts if c["user_id"] == p2_id]
                if len(p1_done) >= CHALLENGE_CASTS and len(p2_done) >= CHALLENGE_CASTS:
                    p1_total = sum(c["weight"] for c in p1_done)
                    p2_total = sum(c["weight"] for c in p2_done)
                    if p1_total == p2_total:
                        winner_id = None
                    elif p1_total > p2_total:
                        winner_id = p1_id
                    else:
                        winner_id = p2_id
                    total_pot = active_challenge["stakes"] * 2
                    await db_social.resolve_challenge(
                        active_challenge["challenge_id"], winner_id, total_pot,
                    )
                    if interaction.channel:
                        await self._announce_challenge_result(
                            interaction, active_challenge, winner_id,
                            p1_total, p2_total, total_pot,
                        )

        # Codex tier completion (only possible on a first-ever catch)
        codex_completions: list[dict] = []
        if is_new:
            fresh_codex = await db.get_codex(uid)
            already_earned = await db.get_achievements(uid)
            codex_completions = await self._check_codex_completion(uid, tier, fresh_codex, already_earned)
            for comp in codex_completions:
                await db.grant_achievement(uid, comp["badge"])
                await db.grant_codex_reward(uid, comp["coins"], comp["xp"])
                new_badges.append(comp["badge"])

        await db.add_history_entry(
            uid, fish_id, tier, weight, xp, coins, escaped, zone_id,
        )

        await interaction.followup.send(
            view=FishCatchLayout(
                fish_id=fish_id, tier=tier, weight=weight, xp=xp, coins=coins,
                escaped=escaped, profile=profile, zone=zone, cooldown=cooldown,
                is_new=is_new, leveled_up=leveled_up, new_level=new_level,
                record_broken=record_broken, new_badges=new_badges,
                daily_bonus=daily_bonus, challenge_cast=challenge_cast_num,
                user_mention=interaction.user.mention,
                escape_penalty=escape_penalty,
                rod_dur=new_dur, rod_max_dur=max_dur,
                is_night=is_night, weather=weather_data,
            ),
        )

        # Codex tier completion announcement (public, channel)
        if codex_completions and interaction.channel:
            for comp in codex_completions:
                await self._announce_codex_completion(interaction, comp)

        # Boss spawn check (non-ephemeral, posted to channel)
        if not escaped and interaction.channel:
            await self._maybe_spawn_boss(interaction, zone_id, uid)

    # ── Achievement checker ────────────────────────────────────────────────

    async def _check_achievements(
        self, uid, profile, fish_id, tier, escaped, weight, zone_id,
    ) -> list[str]:
        earned     = await db.get_achievements(uid)
        new_badges: list[str] = []

        async def grant(badge_id: str):
            if badge_id not in earned:
                await db.grant_achievement(uid, badge_id)
                new_badges.append(badge_id)

        if escaped:
            return new_badges

        if profile["total_catches"] == 1:           await grant("badge_first_cast")
        if profile["total_catches"] >= 100:         await grant("badge_century_catcher")
        if tier == "rare" and profile.get("rare_catches", 0) >= 10:
            await grant("badge_rare_hunter")
        if tier == "epic":                          await grant("badge_epic_discovery")
        if tier == "legendary" and profile.get("legendary_catches", 0) >= 5:
            await grant("badge_legendary_angler")
        if zone_id == "zone_void_rift":             await grant("badge_void_walker")
        if zone_id == "zone_storm_bay":             await grant("badge_storm_chaser")
        if zone_id == "zone_shattered_shoal":       await grant("badge_shattered")
        if zone_id == "zone_aether_depths":         await grant("badge_aether_touched")
        if weight >= 500:                           await grant("badge_big_game")
        if profile["hot_streak"] >= 20:             await grant("badge_hot_streak_max")
        if datetime.now(timezone.utc).hour < 5:     await grant("badge_night_fisher")

        codex = await db.get_codex(uid)
        if len(codex) >= TOTAL_FISH:                 await grant("badge_full_codex")
        if profile["prestige"] >= 1:                await grant("badge_prestige")

        lv = level_from_xp(profile["total_xp"])
        if lv >= 10:  await grant("title_apprentice_angler")
        if lv >= 30:  await grant("title_veteran_fisher")
        if lv >= 50:  await grant("title_master_angler")
        if lv >= 60:  await grant("title_depths_walker")
        if lv >= 75:  await grant("title_voidtouched")
        if profile.get("nqsc_fishes", 0) >= 25:    await grant("title_shadow_fisher")
        if profile.get("void_fishes", 0) >= 10:    await grant("title_void_walker")

        return new_badges

    async def _check_codex_completion(
        self, uid: str, tier: str, codex: dict, earned: set[str],
    ) -> list[dict]:
        """Return reward dicts for any codex tiers just completed by this catch."""
        completions: list[dict] = []

        # Per-tier check
        reward = CODEX_TIER_REWARDS.get(tier)
        if reward and reward["badge"] not in earned:
            tier_fish_ids = [fid for fid, fd in FISH.items() if fd["tier"] == tier]
            if all(fid in codex for fid in tier_fish_ids):
                completions.append({"tier": tier, **reward})

        # Full codex check (all 60 fish)
        full_reward = CODEX_TIER_REWARDS["full"]
        if full_reward["badge"] not in earned and len(codex) >= TOTAL_FISH:
            completions.append({"tier": "full", **full_reward})

        return completions

    async def _announce_codex_completion(
        self, interaction: Interaction, comp: dict,
    ) -> None:
        """Post a public channel message when a player completes a codex tier."""
        tier = comp["tier"]
        if tier == "full":
            label   = "Full Codex"
            color   = 0xFFD700
            blurb   = "Every fish species in the game — discovered."
        else:
            label   = f"{TIER_LABEL[tier]} Tier"
            color   = TIER_COLOR.get(tier, 0xFFFFFF)
            blurb   = f"All {TIER_LABEL[tier].lower()} fish found."

        coins, xp = comp["coins"], comp["xp"]
        view = LayoutView(timeout=None)
        c = Container(accent_color=color)
        c.add_item(TextDisplay(
            f"## 📖 Codex Complete — {label}\n"
            f"{interaction.user.mention} has discovered every **{label}** fish.\n"
            f"{blurb}\n"
            f"-# Reward: +{coins:,} coins · +{xp:,} XP"
        ))
        view.add_item(c)
        await interaction.channel.send(view=view)

    async def _maybe_spawn_boss(self, interaction: Interaction, zone_id: str, uid: str) -> None:
        """Roll for boss spawn. If triggered, post a public fight message."""
        guild_id = str(interaction.guild_id) if interaction.guild_id else "0"
        # Don't spawn if one is already active in this zone
        existing = await db.get_active_boss_in_zone(zone_id, guild_id)
        if existing:
            return
        for boss_id, boss in BOSSES.items():
            if zone_id not in boss["zones"]:
                continue
            if random.random() > boss["spawn_chance"]:
                continue
            fight_id = str(uuid.uuid4())
            await db.create_boss_fight(
                fight_id, boss_id, zone_id, boss["hp"], boss["timeout"],
                guild_id, str(interaction.channel_id),
            )
            view = BossFightLayout(fight_id, boss_id, zone_id)
            msg = await interaction.channel.send(view=view)
            await db.set_boss_message_id(fight_id, str(msg.id))
            break  # only one boss per cast

    async def _post_catch_side_effects(
        self, uid: str, tier: str, weight: float, zone_id: str, escaped: bool
    ) -> None:
        """Update daily quest progress and crew XP after a successful catch."""
        if escaped:
            return
        today = _today()

        # Crew XP
        crew = await db.get_crew_by_member(uid)
        if crew:
            crew_xp = CREW_XP_PER_CATCH.get(tier, 2)
            await db.add_crew_xp(crew["crew_id"], uid, crew_xp)
            # Check crew level milestones
            new_lv = _crew_level(crew["crew_xp"] + crew_xp)
            if new_lv >= 10:
                await db.grant_achievement(uid, "badge_crew_veteran")

        # Daily quests
        rows = await db.get_daily_quests(uid, today)
        if not rows:
            return
        q_map = {q["id"]: q for q in QUEST_POOL}
        for row in rows:
            if row["completed"]:
                continue
            qdata  = q_map.get(row["quest_id"], {})
            qtype  = qdata.get("type")
            target = qdata.get("target", 1)

            if qtype == "catch_count":
                await db.update_quest_progress(uid, today, row["quest_id"], 1)
            elif qtype == "tier_count" and qdata.get("tier") == tier:
                await db.update_quest_progress(uid, today, row["quest_id"], 1)
            elif qtype == "zone_count" and qdata.get("zone") == zone_id:
                await db.update_quest_progress(uid, today, row["quest_id"], 1)
            elif qtype == "weight" and weight >= qdata.get("target", 0):
                await db.update_quest_progress(uid, today, row["quest_id"], 1)

            # Re-check completion
            fresh = await db.get_daily_quests(uid, today)
            for fr in fresh:
                if fr["quest_id"] == row["quest_id"] and fr["progress"] >= target and not fr["completed"]:
                    await db.mark_quest_complete(uid, today, row["quest_id"])

    # ── /fishing group ─────────────────────────────────────────────────────

    fishing = app_commands.Group(name="fishing", description="Fishing system commands")

    # ── /fishing guide ─────────────────────────────────────────────────────

    @fishing.command(name="guide", description="📖 New to fishing? Read this first!")
    async def guide(self, interaction: Interaction):
        await interaction.response.send_message(
            view=GuideLayout(interaction.user.id), ephemeral=True,
        )

    # ── /fishing profile ───────────────────────────────────────────────────

    @fishing.command(name="profile", description="View your fishing profile.")
    @app_commands.describe(user="View another user's profile")
    async def profile(self, interaction: Interaction, user: discord.User | None = None):
        target  = user or interaction.user
        uid     = str(target.id)
        profile = await db.get_profile(uid)
        if not profile:
            msg = ("You haven't fished yet! Use `/fish` to start."
                   if target == interaction.user
                   else f"{target.display_name} hasn't fished yet.")
            await interaction.response.send_message(msg, ephemeral=True)
            return
        gear     = await db.get_equipment(uid)
        codex    = await db.get_codex(uid)
        earned   = await db.get_achievements(uid)
        buff_row = await db.get_active_buff(uid)
        await interaction.response.send_message(
            view=ProfileLayout(target, profile, gear, codex, earned, buff_row, interaction.user.id),
        )

    # ── /fishing zones ─────────────────────────────────────────────────────

    @fishing.command(name="zones", description="View and travel to fishing zones.")
    async def zones(self, interaction: Interaction):
        uid     = str(interaction.user.id)
        profile = await db.ensure_profile(uid)
        gear    = await db.get_equipment(uid)
        await interaction.response.send_message(
            view=ZonesLayout(profile, gear, interaction.user.id),
            ephemeral=True,
        )

    # ── /fishing shop ──────────────────────────────────────────────────────

    @fishing.command(name="shop", description="Browse and buy from the fishing shop.")
    async def shop(self, interaction: Interaction):
        uid     = str(interaction.user.id)
        profile = await db.ensure_profile(uid)
        gear    = await db.get_equipment(uid)
        inv     = await db.get_inventory(uid)
        await interaction.response.send_message(
            view=ShopLayout(profile, gear, inv, interaction.user.id),
            ephemeral=True,
        )

    # ── /fishing buy ───────────────────────────────────────────────────────

    @fishing.command(name="buy", description="Buy an item from the fishing shop.")
    @app_commands.describe(item_id="Search by name or ID", quantity="How many (default 1)")
    @app_commands.autocomplete(item_id=_ac_buy)
    async def buy(self, interaction: Interaction, item_id: str, quantity: int = 1):
        if quantity < 1:
            await interaction.response.send_message("Quantity must be at least 1.", ephemeral=True)
            return
        item_id = item_id.strip().lower()
        data    = ALL_GEAR.get(item_id) or ALL_CONSUMABLES.get(item_id)
        if not data:
            await interaction.response.send_message(
                f"Unknown item: `{item_id}`. Use `/fishing shop` to browse.", ephemeral=True,
            )
            return
        price = data.get("price", 0) * quantity
        uid   = str(interaction.user.id)
        await db.ensure_profile(uid)
        ok = await db.spend_coins(uid, price)
        if not ok:
            profile = await db.get_profile(uid)
            coins   = profile["coins"] if profile else 0
            await interaction.response.send_message(
                f"Not enough coins. Need **{price:,}**, you have **{coins:,}**.", ephemeral=True,
            )
            return
        await db.add_item(uid, item_id, quantity)
        c = Container(accent_color=Color(0x2ECC40))
        c.add_item(TextDisplay(
            f"## ✅ Purchased!\n"
            f"{e(item_id)} **{data['name']}** ×{quantity} for **{price:,}** coins.\n"
            f"-# Use `/fishing equip` to put it on."
        ))
        await interaction.response.send_message(view=_Panel(c), ephemeral=True)

    # ── /fishing equip ─────────────────────────────────────────────────────

    @fishing.command(name="equip", description="Equip an item from your inventory.")
    @app_commands.describe(item_id="Search by name — shows only items you own")
    @app_commands.autocomplete(item_id=_ac_equip)
    async def equip(self, interaction: Interaction, item_id: str):
        item_id = item_id.strip().lower()
        uid     = str(interaction.user.id)
        await db.ensure_profile(uid)

        slot = GEAR_SLOT.get(item_id)
        if not slot:
            if item_id in LURES:   slot = "lure"
            elif item_id in BAITS: slot = "bait"
            elif item_id in BUFFS:
                await interaction.response.send_message(
                    "Buffs can't be equipped — use `/fishing use` to activate them.", ephemeral=True,
                )
                return
        if not slot:
            await interaction.response.send_message(
                f"Unknown item: `{item_id}`.", ephemeral=True,
            )
            return
        if await db.get_item_count(uid, item_id) == 0:
            await interaction.response.send_message(
                "You don't own that item. Buy it with `/fishing buy`.", ephemeral=True,
            )
            return
        await db.set_equipment_slot(uid, slot, item_id)
        data = ALL_GEAR.get(item_id) or ALL_CONSUMABLES.get(item_id, {})
        c = Container(accent_color=Color(0x2ECC40))
        c.add_item(TextDisplay(
            f"## ⚙️ Equipped!\n"
            f"{e(item_id)} **{data.get('name', item_id)}** → **{slot}** slot"
        ))
        await interaction.response.send_message(view=_Panel(c), ephemeral=True)

    # ── /fishing unequip ───────────────────────────────────────────────────

    @fishing.command(name="unequip", description="Remove an optional gear slot.")
    @app_commands.describe(slot="Which slot to clear")
    @app_commands.choices(slot=[
        app_commands.Choice(name="Tackle Box", value="tackle_box"),
        app_commands.Choice(name="Vest",       value="vest"),
        app_commands.Choice(name="Boat",       value="boat"),
        app_commands.Choice(name="Lure",       value="lure"),
        app_commands.Choice(name="Bait",       value="bait"),
    ])
    async def unequip(self, interaction: Interaction, slot: str):
        uid = str(interaction.user.id)
        await db.ensure_profile(uid)
        await db.set_equipment_slot(uid, slot, None)
        c = Container(accent_color=Color(0xAAAAAA))
        c.add_item(TextDisplay(f"Unequipped **{slot}** slot."))
        await interaction.response.send_message(view=_Panel(c), ephemeral=True)

    # ── /fishing use ───────────────────────────────────────────────────────

    @fishing.command(name="use", description="Activate a buff item.")
    @app_commands.describe(item_id="Search by name — shows buffs you own")
    @app_commands.autocomplete(item_id=_ac_use)
    async def use(self, interaction: Interaction, item_id: str):
        item_id = item_id.strip().lower()
        buff    = ALL_CONSUMABLES.get(item_id)
        if not buff or "duration" not in buff:
            await interaction.response.send_message(f"`{item_id}` is not a usable buff.", ephemeral=True)
            return
        uid = str(interaction.user.id)
        await db.ensure_profile(uid)
        if await db.get_item_count(uid, item_id) == 0:
            await interaction.response.send_message(
                "You don't have any of that buff.", ephemeral=True,
            )
            return
        await db.remove_item(uid, item_id, 1)
        await db.apply_buff(uid, item_id, buff["duration"])
        duration_mins = buff["duration"] // 60
        duration_str  = f"{duration_mins // 60}h" if duration_mins >= 60 else f"{duration_mins}m"
        c = Container(accent_color=Color(0xF39C12))
        c.add_item(TextDisplay(
            f"## 🧪 Buff Activated!\n"
            f"{e(item_id)} **{buff['name']}**\n"
            f"{buff['desc']} — lasts **{duration_str}**."
        ))
        await interaction.response.send_message(view=_Panel(c), ephemeral=True)

    # ── /fishing inventory ─────────────────────────────────────────────────

    @fishing.command(name="inventory", description="View your gear and items.")
    async def inventory(self, interaction: Interaction):
        uid     = str(interaction.user.id)
        profile = await db.ensure_profile(uid)
        gear    = await db.get_equipment(uid)
        inv     = await db.get_inventory(uid)
        await interaction.response.send_message(
            view=InventoryLayout(uid, profile, gear, inv, interaction.user.id),
        )

    # ── /fishing codex ─────────────────────────────────────────────────────

    @fishing.command(name="codex", description="Browse your interactive fish collection.")
    async def codex(self, interaction: Interaction):
        uid   = str(interaction.user.id)
        codex = await db.get_codex(uid)
        await interaction.response.send_message(view=CodexLayout(codex, interaction.user.id))

    # ── /fishing leaderboard ───────────────────────────────────────────────

    @fishing.command(name="leaderboard", description="Top fishers on the server.")
    @app_commands.describe(sort="Sort by which stat")
    @app_commands.choices(sort=[
        app_commands.Choice(name="XP",      value="total_xp"),
        app_commands.Choice(name="Catches", value="total_catches"),
        app_commands.Choice(name="Coins",   value="coins"),
        app_commands.Choice(name="Prestige",value="prestige"),
    ])
    async def leaderboard(self, interaction: Interaction, sort: str = "total_xp"):
        await interaction.response.defer()
        rows = await db.get_leaderboard(sort, limit=50)
        await interaction.followup.send(
            view=FishLeaderboardLayout(rows, sort, interaction.guild, interaction.user.id),
        )

    # ── /fishing prestige ──────────────────────────────────────────────────

    @fishing.command(name="prestige", description="Prestige your fishing level (requires level 100).")
    async def prestige(self, interaction: Interaction):
        uid     = str(interaction.user.id)
        profile = await db.ensure_profile(uid)
        lv      = level_from_xp(profile["total_xp"])
        if lv < MAX_LEVEL:
            await interaction.response.send_message(
                f"You need **Level {MAX_LEVEL}** first. You're at **Level {lv}**.", ephemeral=True,
            )
            return
        cost = prestige_coin_cost(profile["prestige"])
        if profile["coins"] < cost:
            await interaction.response.send_message(
                f"Prestige requires **{cost:,} coins** (scales with prestige rank). "
                f"You have **{profile['coins']:,}**.", ephemeral=True,
            )
            return
        # Coins are wiped entirely by do_prestige — no separate spend needed
        new_prestige = profile["prestige"] + 1
        await db.do_prestige(uid)
        next_cost = prestige_coin_cost(new_prestige)
        xp_bonus   = int(new_prestige * PRESTIGE_XP_BONUS_PCT   * 100)
        coin_bonus = int(new_prestige * PRESTIGE_COIN_BONUS_PCT * 100)
        c = Container(accent_color=Color(0xF1C40F))
        c.add_item(TextDisplay(f"# ⭐ Prestige {new_prestige}!"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay(
            f"You have ascended to **Prestige {new_prestige}**!\n\n"
            f"**Reset:**\n"
            f"• Level reset to **1** · Zone reset to **Novice Pond**\n"
            f"• Gear reset to starter · All coins & consumables lost\n\n"
            f"**Permanent bonuses (this prestige and beyond):**\n"
            f"• +**{xp_bonus}%** XP per catch\n"
            f"• +**{coin_bonus}%** coins per catch\n"
            f"• Codex, achievements & titles are preserved"
            + ("\n• 🌌 **The Nameless Deep** is now accessible!" if new_prestige == 1 else "")
            + f"\n\n-# Prestige cost: {cost:,} coins · Next prestige: {next_cost:,} coins"
        ))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay(f"-# Prestige rank: {'⭐' * new_prestige}"))
        await interaction.response.send_message(view=_Panel(c))

    # ── /fishing repair ────────────────────────────────────────────────────

    @fishing.command(name="repair", description="Repair your equipped rod.")
    async def repair(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        uid       = str(interaction.user.id)
        profile   = await db.ensure_profile(uid)
        gear      = await db.get_equipment(uid)
        rod_id    = gear.get("rod") or "rod_driftwood"
        rod_def   = RODS.get(rod_id) or ALL_GEAR.get(rod_id) or {}
        max_dur   = rod_def.get("max_dur", 40)
        rod_name  = rod_def.get("name", "Rod")
        rod_price = rod_def.get("price", 0)

        dur_row = await db.get_rod_durability(uid, rod_id)
        current_dur = dur_row["current_dur"] if dur_row else max_dur

        if current_dur >= max_dur:
            c = Container(accent_color=Color(0x2ECC40))
            c.add_item(TextDisplay(
                f"## 🔧 Nothing to Repair\n"
                f"**{rod_name}** is at full durability.\n"
                f"{_dur_bar(current_dur, max_dur)}  `{current_dur}/{max_dur}`"
            ))
            await interaction.followup.send(view=_Panel(c), ephemeral=True)
            return

        lv = level_from_xp(profile["total_xp"])
        missing_dur = max_dur - current_dur
        if lv <= 20:
            cost_per_dur = max(2.0, lv * 0.4)   # lv1=2g, lv10=4g, lv20=8g
        else:
            cost_per_dur = 8.0 + (lv - 20) * 1.2
        cost = max(10, int(missing_dur * cost_per_dur))

        await interaction.followup.send(
            view=_RepairView(
                uid=uid, rod_id=rod_id, rod_name=rod_name,
                rod_price=rod_price, current_dur=current_dur, max_dur=max_dur,
                cost=cost, coins=profile["coins"], author_id=interaction.user.id,
            ),
            ephemeral=True,
        )

    # ── /fishing history ───────────────────────────────────────────────────

    @fishing.command(name="history", description="View your recent catches.")
    async def history(self, interaction: Interaction):
        uid  = str(interaction.user.id)
        rows = await db.get_history(uid, limit=15)
        await interaction.response.send_message(
            view=HistoryLayout(rows, interaction.user.id),
            ephemeral=True,
        )

    # ── /fishing weather ───────────────────────────────────────────────────

    @fishing.command(name="weather", description="Check the current fishing weather.")
    async def weather(self, interaction: Interaction):
        if not interaction.guild:
            await interaction.response.send_message(
                "Weather is only tracked in servers.", ephemeral=True,
            )
            return
        gid         = str(interaction.guild.id)
        weather_row = await db_social.get_weather(gid)
        if weather_row is None:
            w_id     = random.choice(list(WEATHER_STATES.keys()))
            min_dur, max_dur_w = WEATHER_DURATION_SECS
            duration = random.randint(min_dur, max_dur_w)
            weather_row = await db_social.set_weather(gid, w_id, duration)

        w       = WEATHER_STATES[weather_row["weather_id"]]
        ends_in = max(0, int(weather_row["ends_at"] - time.time()))
        hours   = ends_in // 3600
        mins    = (ends_in % 3600) // 60

        mods = []
        if w["xp_mult"] != 1.0:
            mods.append(f"{'+'  if w['xp_mult']>1 else ''}{int((w['xp_mult']-1)*100)}% XP")
        if w["coin_mult"] != 1.0:
            mods.append(f"{'+'  if w['coin_mult']>1 else ''}{int((w['coin_mult']-1)*100)}% coins")
        if w["weight_mult"] != 1.0:
            mods.append(f"{'+'  if w['weight_mult']>1 else ''}{int((w['weight_mult']-1)*100)}% weight")
        mods_str = "  ·  ".join(mods) if mods else "No modifiers"

        expires_str = f"{hours}h {mins}m" if hours else f"{mins}m"

        c = Container(accent_color=Color(0x3498DB))
        c.add_item(TextDisplay(
            f"## {w['emoji']} {w['name']}\n"
            f"{w['desc']}\n\n"
            f"**Effect:** {mods_str}\n"
            f"-# Changes in {expires_str}"
        ))
        await interaction.response.send_message(view=_Panel(c), ephemeral=True)

    # ── /fishing title ─────────────────────────────────────────────────────

    @fishing.command(name="title", description="Set your active fishing title.")
    @app_commands.describe(title_id="Choose from titles you've earned")
    @app_commands.autocomplete(title_id=_ac_title)
    async def title(self, interaction: Interaction, title_id: str):
        title_id = title_id.strip().lower()
        uid      = str(interaction.user.id)
        earned   = await db.get_achievements(uid)
        if title_id not in TITLES:
            await interaction.response.send_message(
                "Unknown title. Use autocomplete to see your earned titles.", ephemeral=True,
            )
            return
        if title_id not in earned:
            await interaction.response.send_message(
                f"You haven't earned **{TITLES[title_id]['name']}** yet.", ephemeral=True,
            )
            return
        await db.set_title(uid, title_id)
        tdata = TITLES[title_id]
        bonus = tdata.get("bonus", {})
        bonus_lines = []
        if bonus.get("coin_pct"):
            bonus_lines.append(f"+{int(bonus['coin_pct']*100)}% coins per catch")
        if bonus.get("xp_pct"):
            bonus_lines.append(f"+{int(bonus['xp_pct']*100)}% XP per catch")
        bonus_text = ("\n-# 🎁 " + " · ".join(bonus_lines)) if bonus_lines else ""
        c = Container(accent_color=Color(0x2ECC40))
        c.add_item(TextDisplay(
            f"## 🏅 Title Updated!\n"
            f"Now displaying: {e(title_id)} **{tdata['name']}**"
            f"{bonus_text}"
        ))
        await interaction.response.send_message(view=_Panel(c), ephemeral=True)


    # ── /fishing expedition ────────────────────────────────────────────────

    @fishing.command(name="expedition", description="Send your boat on a timed expedition for passive rewards.")
    async def expedition(self, interaction: Interaction):
        uid        = str(interaction.user.id)
        profile    = await db.ensure_profile(uid)
        gear       = await db.get_equipment(uid)
        expedition = await db.get_expedition(uid)
        # Pass boat into profile dict so layout can access it
        profile["_boat"] = gear.get("boat")
        await interaction.response.send_message(
            view=ExpeditionLayout(profile, expedition, interaction.user.id, cog=self),
            ephemeral=True,
        )

    # ── /fishing crew ──────────────────────────────────────────────────────

    _crew = app_commands.Group(name="crew", description="Manage and view fishing crews.")
    fishing.add_command(_crew)

    @_crew.command(name="info", description="View your fishing crew.")
    async def crew_info(self, interaction: Interaction):
        await interaction.response.defer()
        uid     = str(interaction.user.id)
        crew    = await db.get_crew_by_member(uid)
        members = await db.get_crew_members(crew["crew_id"]) if crew else []
        await interaction.followup.send(
            view=CrewLayout(crew, members, interaction.user.id, interaction.user.display_name),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @_crew.command(name="create", description="Found a new fishing crew.")
    @app_commands.describe(name="Your crew's name (max 32 characters)")
    async def crew_create(self, interaction: Interaction, name: str):
        name = name.strip()[:32]
        if not name:
            await interaction.response.send_message("Name can't be empty.", ephemeral=True)
            return
        uid = str(interaction.user.id)
        existing = await db.get_crew_by_member(uid)
        if existing:
            await interaction.response.send_message("You're already in a crew. Leave first.", ephemeral=True)
            return
        crew_id = str(uuid.uuid4())
        ok = await db.create_crew(crew_id, name, uid)
        if not ok:
            await interaction.response.send_message(f"A crew named **{name}** already exists.", ephemeral=True)
            return
        await db.grant_achievement(uid, "badge_crew_founder")
        c = Container(accent_color=Color(0xE67E22))
        c.add_item(TextDisplay(
            f"# 🏴‍☠️ Crew Founded!\n"
            f"**{name}** is ready to sail.\n"
            f"Invite members with `/fishing crew invite @user`."
        ))
        await interaction.response.send_message(view=_Panel(c))

    @_crew.command(name="join", description="Join an existing fishing crew.")
    @app_commands.describe(name="The crew's exact name")
    async def crew_join(self, interaction: Interaction, name: str):
        await interaction.response.defer()
        uid = str(interaction.user.id)
        if await db.get_crew_by_member(uid):
            await interaction.followup.send("Leave your current crew first.", ephemeral=True)
            return
        crew = await db.get_crew_by_name(name.strip())
        if not crew:
            await interaction.followup.send(f"No crew named **{name}** found.", ephemeral=True)
            return
        if await db.get_crew_member_count(crew["crew_id"]) >= CREW_MAX_MEMBERS:
            await interaction.followup.send("That crew is full.", ephemeral=True)
            return
        await db.join_crew(crew["crew_id"], uid)
        c = Container(accent_color=Color(0xE67E22))
        c.add_item(TextDisplay(f"# ⚓ Joined **{crew['name']}**!\nFish together to earn crew XP and unlock perks."))
        await interaction.followup.send(view=_Panel(c))

    @_crew.command(name="leave", description="Leave your current fishing crew.")
    async def crew_leave(self, interaction: Interaction):
        uid  = str(interaction.user.id)
        crew = await db.get_crew_by_member(uid)
        if not crew:
            await interaction.response.send_message("You're not in a crew.", ephemeral=True)
            return
        if crew["captain_id"] == uid:
            members = await db.get_crew_members(crew["crew_id"])
            if len(members) > 1:
                await interaction.response.send_message(
                    "You're the captain — transfer captaincy or disband the crew first.", ephemeral=True
                )
                return
            await db.disband_crew(crew["crew_id"])
            await interaction.response.send_message(f"**{crew['name']}** has been disbanded.", ephemeral=True)
            return
        await db.leave_crew(uid)
        await interaction.response.send_message(f"You left **{crew['name']}**.", ephemeral=True)

    @_crew.command(name="disband", description="Disband your crew (captain only).")
    async def crew_disband(self, interaction: Interaction):
        uid  = str(interaction.user.id)
        crew = await db.get_crew_by_member(uid)
        if not crew or crew["captain_id"] != uid:
            await interaction.response.send_message("You're not a crew captain.", ephemeral=True)
            return
        await db.disband_crew(crew["crew_id"])
        await interaction.response.send_message(f"**{crew['name']}** has been disbanded.", ephemeral=True)

    @_crew.command(name="leaderboard", description="Top fishing crews on the server.")
    async def crew_leaderboard(self, interaction: Interaction):
        await interaction.response.defer()
        rows = await db.get_crew_leaderboard(limit=10)
        if not rows:
            await interaction.followup.send("No crews yet!", ephemeral=True)
            return
        c = Container(accent_color=Color(0xE67E22))
        c.add_item(TextDisplay("# 🏴‍☠️ Crew Leaderboard"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        lines = []
        medals = ["🥇", "🥈", "🥉"]
        for i, row in enumerate(rows):
            lv     = _crew_level(row["crew_xp"])
            medal  = medals[i] if i < 3 else f"{i+1}."
            lines.append(f"{medal} **{row['name']}** — Lv. {lv} · {row['crew_xp']:,} XP")
        c.add_item(TextDisplay("\n".join(lines)))
        await interaction.followup.send(view=_Panel(c))

    # ── /fishing patchnotes ─────────────────────────────────────────────────

    @fishing.command(name="patchnotes", description="Post a fishing patch note to this channel.")
    @app_commands.describe(version="Which patch note to post")
    @app_commands.choices(version=[
        app_commands.Choice(name="Update 3 — Boss Difficulty, Inventory, Endgame Zones", value="update3"),
        app_commands.Choice(name="Update 2 — Durability, Weather, Night Fishing, History", value="update2"),
        app_commands.Choice(name="Update 1 — Enchantments, Challenges, Tournaments", value="update1"),
        app_commands.Choice(name="Full Release", value="v1"),
    ])
    async def patchnotes(self, interaction: Interaction, version: str = "update3"):
        if not await is_staff(interaction, quiet=True):
            await interaction.response.send_message("Staff only.", ephemeral=True)
            return

        if version == "update3":
            await self._post_patchnote_update3(interaction)
            return

        if version == "update1":
            await self._post_patchnote_update1(interaction)
            return

        if version == "update2":
            await self._post_patchnote_update2(interaction)
            return

        ORANGE = Color(0xE67E22)
        BLUE   = Color(0x3498DB)
        PURPLE = Color(0x9B59B6)
        GREEN  = Color(0x2ECC71)

        await interaction.response.defer(ephemeral=True)

        # ── Header ──
        c_header = Container(accent_color=ORANGE)
        c_header.add_item(TextDisplay(
            "# 🎣 Fishing — Full Release\n"
            "Everything you need to know is below. "
            "For a deeper breakdown of mechanics, check **/fishing guide**."
        ))

        # ── Core commands ──
        c_commands = Container(accent_color=BLUE)
        c_commands.add_item(TextDisplay(
            "## Commands\n"
            "`/fishing fish` — Cast your line\n"
            "`/fishing profile` — Your stats, level, XP, prestige, and achievements\n"
            "`/fishing shop` — Buy rods, reels, hooks, bait, lures, and more\n"
            "`/fishing inventory` — View your equipped gear and bag\n"
            "`/fishing codex` — Encyclopedia of every fish\n"
            "`/fishing leaderboard` — Top fishers on the server"
        ))

        # ── Zones ──
        c_zones = Container(accent_color=BLUE)
        c_zones.add_item(TextDisplay(
            "## Zones\n"
            "Zones unlock as you level up. Higher zones drop rarer fish with no common padding.\n\n"
            "```\n"
            "Novice Pond         Lv. 1\n"
            "River Delta         Lv. 5\n"
            "Shallow Reef        Lv. 10    (boat)\n"
            "NQSC Reservoir      Lv. 15\n"
            "Coastal Cliffs      Lv. 20    (boat)\n"
            "Storm Bay           Lv. 25    (boat)\n"
            "Dreamscape Lake     Lv. 30    (Fishing Vessel)\n"
            "Ancient River       Lv. 35    (Fishing Vessel)\n"
            "Forgotten Shore     Lv. 40    (Fishing Vessel)\n"
            "Abyssal Trench      Lv. 45    (Shadow Galleon)\n"
            "Void Rift           Lv. 50    (Shadow Galleon)\n"
            "The Nameless Deep   Lv. 60    (Shadow Galleon + Prestige 1)\n"
            "```"
        ))

        # ── Tiers ──
        c_tiers = Container(accent_color=BLUE)
        c_tiers.add_item(TextDisplay(
            "## Fish Tiers\n"
            "There are **60+ fish** across six tiers. Rarer tiers give more XP and coins.\n\n"
            "⬜ **Common** — Everywhere, low value, fast early XP\n"
            "🟩 **Uncommon** — Solid mid-game income\n"
            "🟦 **Rare** — Worth hunting, decent zones required\n"
            "🟪 **Epic** — High-level zones, good gear recommended\n"
            "🟨 **Legendary** — End-game. Big coins and XP.\n"
            "🟥 **Mythic** — The Nameless Deep only. Extremely rare.\n\n"
            "Use `/fishing codex` to track what you've found."
        ))

        # ── Expeditions ──
        c_exp = Container(accent_color=GREEN)
        c_exp.add_item(TextDisplay(
            "## ⚓ Expeditions — NEW\n"
            "Send your boat on a voyage and collect the loot when you return. "
            "No casting needed.\n\n"
            "```\n"
            "Coastal Waters   2h / 6h / 12h   Common → Rare\n"
            "Open Sea         2h / 6h / 12h   Uncommon → Epic\n"
            "Abyss Route      2h / 6h / 12h   Epic → Mythic\n"
            "```\n"
            "Some items drop **exclusively from expeditions**. "
            "Boat tier determines which routes you can access.\n\n"
            "`/fishing expedition`"
        ))

        # ── Bosses ──
        saltjaw   = e("boss_saltjaw")   or "🦈"
        kraken    = e("boss_kraken")    or "🐙"
        leviathan = e("boss_leviathan") or "🌌"
        c_bosses = Container(accent_color=PURPLE)
        c_bosses.add_item(TextDisplay(
            "## ⚔️ Sea Bosses — NEW\n"
            "Rarely while casting, a boss surfaces. Everyone in the zone can pile in. "
            "Loot is split by damage dealt.\n\n"
            f"{saltjaw} **Saltjaw the Ancient** — `120 HP` · Solo-able · Coastal zones · 5 min\n"
            f"{kraken} **The Kraken** — `280 HP` · 2+ players · Deep zones · 7 min\n"
            f"{leviathan} **Void Leviathan** — `500 HP` · 3+ players · Endgame zones · 10 min\n\n"
            "Your damage scales with rod tier, hook tier, and prestige."
        ))

        # ── Crews ──
        c_crews = Container(accent_color=GREEN)
        c_crews.add_item(TextDisplay(
            "## 🏴‍☠️ Fishing Crews — NEW\n"
            "Form a permanent crew of up to **10 members**. "
            "Every catch earns the crew XP. Reach **Lv. 20** to unlock all perks.\n\n"
            "```\n"
            "Lv.  3   Bonus catch chance\n"
            "Lv.  5   Rare fish rate up\n"
            "Lv.  8   Coin bonus\n"
            "Lv. 10   XP bonus\n"
            "Lv. 15   Epic fish rate up\n"
            "Lv. 20   Legendary fish rate up\n"
            "```\n"
            "`/fishing crew create` · `join` · `info` · `leaderboard`"
        ))

        # ── Quests ──
        c_quests = Container(accent_color=GREEN)
        c_quests.add_item(TextDisplay(
            "## 📋 Daily Quests — NEW\n"
            "Three quests refresh every day at midnight. "
            "Complete all three to keep your streak — streaks give bonus rewards and count toward achievements.\n\n"
            "Quest types include catch targets, specific tiers, zones, weight records, "
            "expedition completions, and boss participation.\n\n"
            "`/fishing quests`"
        ))

        # ── Footer ──
        c_footer = Container(accent_color=ORANGE)
        c_footer.add_item(TextDisplay(
            "-# Questions? Check /fishing guide for a full breakdown of mechanics, gear, and zones."
        ))

        class _PatchView(LayoutView):
            def __init__(self):
                super().__init__(timeout=None)
                for c in [c_header, c_commands, c_zones, c_tiers,
                           c_exp, c_bosses, c_crews, c_quests, c_footer]:
                    self.add_item(c)

        await interaction.channel.send(view=_PatchView())
        await interaction.followup.send("Posted.", ephemeral=True)

    async def _post_patchnote_update1(self, interaction: Interaction) -> None:
        """Post the Update 1 patch note."""
        await interaction.response.defer(ephemeral=True)

        ORANGE = Color(0xE67E22)
        BLUE   = Color(0x3498DB)
        PURPLE = Color(0x9B59B6)
        GREEN  = Color(0x2ECC71)
        RED    = Color(0xE74C3C)

        c_header = Container(accent_color=ORANGE)
        c_header.add_item(TextDisplay(
            "# 🎣 Fishing — Update 1\n"
            "New competitive systems, gear enchantments, balance improvements, and quality-of-life. "
            "Full breakdown below."
        ))

        c_enchant = Container(accent_color=PURPLE)
        c_enchant.add_item(TextDisplay(
            "## 🔮 Gear Enchantments — NEW\n"
            "Spend coins to enchant your gear for permanent passive bonuses — with risk.\n\n"
            "Use `/fishing enchant` to open the panel. Pick a slot, pick a tier, roll.\n\n"
            "```\n"
            "Minor  —   8,000 coins   65% success · 25% fail · 10% backfire\n"
            "Major  —  25,000 coins   65% success · 25% fail · 10% backfire\n"
            "Grand  —  60,000 coins   65% success · 25% fail · 10% backfire\n"
            "```\n"
            "**Slots:** Rod · Reel · Line · Hook · Vest\n\n"
            "**Bonus types** (random on success):\n"
            "• **XP Surge** — +% XP per catch\n"
            "• **Lucky Haul** — +% coin value per catch\n"
            "• **Attunement** — +% rare fish chance\n"
            "• **Swift Cast** — reduced cast cooldown\n\n"
            "✅ Success — enchant applied\n"
            "❌ Fail — coins lost, slot unchanged\n"
            "💥 Backfire — coins lost *and* existing enchant destroyed"
        ))

        c_fotd = Container(accent_color=BLUE)
        c_fotd.add_item(TextDisplay(
            "## 🌟 Fish of the Day — NEW\n"
            "Every day a random fish (rare or better) is chosen as the **Fish of the Day**. "
            "Catch it for **3× XP and coins** on that cast. "
            "Resets at midnight."
        ))

        c_challenge = Container(accent_color=RED)
        c_challenge.add_item(TextDisplay(
            "## ⚔️ 1v1 Challenges — NEW\n"
            "Challenge another fisher to a head-to-head duel with coins on the line.\n\n"
            "```\n"
            "/fishing challenge @user <coins>\n"
            "```\n"
            "Both players stake the same amount. Once the challenged player accepts, "
            "each player's next **3 casts** count toward the duel. "
            "Highest total weight wins the pot. Draw splits it.\n\n"
            "No extra commands during the duel — just `/fish` as normal."
        ))

        c_tournament = Container(accent_color=RED)
        c_tournament.add_item(TextDisplay(
            "## 🏆 Fishing Tournaments — NEW\n"
            "Server-wide timed competitions. Staff can start one at any time.\n\n"
            "```\n"
            "/fishing tournament start   [duration_mins] [reward_coins]\n"
            "/fishing tournament status\n"
            "/fishing tournament end\n"
            "```\n"
            "Points are earned per catch based on tier:\n"
            "```\n"
            "Common: 1   Uncommon: 3   Rare: 8\n"
            "Epic: 20    Legendary: 50   Mythic: 150\n"
            "```\n"
            "Top scorer when the timer expires wins the prize coins."
        ))

        c_crew_wars = Container(accent_color=GREEN)
        c_crew_wars.add_item(TextDisplay(
            "## ⚔️ Crew Wars — NEW\n"
            "Every catch contributes XP to your crew's weekly tally. "
            "Check the leaderboard with `/fishing crew wars`.\n\n"
            "Resets every Monday."
        ))

        c_misc = Container(accent_color=BLUE)
        c_misc.add_item(TextDisplay(
            "## Also Added\n"
            "**`/fishing records`** — Hall of Records: server-best weight per species\n"
            "**`/fish` now pings you** — your catch result highlights in your notifications"
        ))

        c_balance = Container(accent_color=ORANGE)
        c_balance.add_item(TextDisplay(
            "## Balance\n"
            "**Prestige cost now scales** — 25,000 coins for Prestige 1, +25,000 per rank after\n\n"
            "**Expedition rewards buffed (~10–15×)** — all routes and durations significantly increased\n\n"
            "**Boss loot buffed** — Saltjaw up to 4k · Kraken up to 30k · Void Leviathan up to 150k\n\n"
            "**Consumable prices raised** — high-end baits, lures, and buffs cost more\n\n"
            "**XP multiplier capped at 5×** — prevents multiplicative stacking from trivialising post-prestige leveling\n\n"
            "**All common fish reachable from first two zones** — no boat required to complete the common tier\n\n"
            "**Codex tier completion rewards** — discover every fish in a tier for a one-time coin + XP bonus and badge; full codex unlocks the **True Angler** title"
        ))

        c_footer = Container(accent_color=ORANGE)
        c_footer.add_item(TextDisplay(
            "-# Questions? Check /fishing guide for a full mechanics breakdown."
        ))

        class _Update1View(LayoutView):
            def __init__(self):
                super().__init__(timeout=None)
                for c in [c_header, c_enchant, c_fotd, c_challenge,
                           c_tournament, c_crew_wars, c_misc, c_balance, c_footer]:
                    self.add_item(c)

        await interaction.channel.send(view=_Update1View())
        await interaction.followup.send("Posted.", ephemeral=True)

    async def _post_patchnote_update2(self, interaction: Interaction) -> None:
        """Post the Update 2 patch note."""
        await interaction.response.defer(ephemeral=True)

        ORANGE = Color(0xE67E22)
        BLUE   = Color(0x3498DB)
        PURPLE = Color(0x9B59B6)
        GREEN  = Color(0x2ECC71)
        RED    = Color(0xE74C3C)

        c_header = Container(accent_color=ORANGE)
        c_header.add_item(TextDisplay(
            "# 🎣 Fishing — Update 2\n"
            "Durability, weather, night fishing, catch history, and a zone rework. "
            "Gear now wears down, the world has conditions, and experienced anglers have new things to think about."
        ))

        c_durability = Container(accent_color=RED)
        c_durability.add_item(TextDisplay(
            "## 🎣 Rod Durability — NEW\n"
            "Rods wear down with every cast. Heavier fish hit harder.\n\n"
            "```\n"
            "Common / Uncommon  —  −1 durability\n"
            "Rare               —  −2 durability\n"
            "Epic               —  −3 durability\n"
            "Legendary          —  −4 durability\n"
            "Mythic             —  −6 durability\n"
            "Escaped cast       —  −1 durability (always)\n"
            "```\n"
            "Your rod's durability bar appears on every catch card.\n\n"
            "🟦 Healthy · 🟨 Worn · 🟥 Critical · 💔 **BROKEN** (no XP bonus until repaired)\n\n"
            "```\n"
            "/fishing repair\n"
            "```\n"
            "Opens the repair panel with current durability and exact cost. "
            "Repair costs scale with rod tier — a fully broken Angler's Legacy costs roughly **74,000 coins**."
        ))

        c_escape = Container(accent_color=RED)
        c_escape.add_item(TextDisplay(
            "## 💸 Escape Penalty — NEW\n"
            "Fish that get away now cost coins. The penalty scales with your wealth.\n\n"
            "```\n"
            "Penalty = max(tier floor, 2% of current coins)\n\n"
            "Common: 5     Uncommon: 15    Rare: 40\n"
            "Epic: 100     Legendary: 300  Mythic: 800\n"
            "```\n"
            "Shown on your catch card when a fish escapes."
        ))

        c_night = Container(accent_color=PURPLE)
        c_night.add_item(TextDisplay(
            "## 🌙 Night Fishing — NEW\n"
            "Cast between **midnight and 5:00 AM UTC** for a flat bonus on every successful catch.\n\n"
            "```\n"
            "🌙 Night Fishing  +20% XP & Coins\n"
            "```\n"
            "Shown as a callout on your catch card. Stacks with Fish of the Day and weather."
        ))

        c_weather = Container(accent_color=BLUE)
        c_weather.add_item(TextDisplay(
            "## 🌦️ Weather — NEW\n"
            "Each server has a live weather state that randomly changes every **4–8 hours**. "
            "Weather modifies XP, coins, or catch weight for everyone fishing in that server.\n\n"
            "```\n"
            "☀️ Clear Skies  —  No modifiers\n"
            "⛈️ Stormy Seas  —  +25% coins  ·  +15% weight\n"
            "🌫️ Dense Fog    —  +20% XP\n"
            "🌕 Moonlit      —  +10% XP  ·  +15% coins\n"
            "🌡️ Heatwave     —  +20% weight  ·  −20% coins\n"
            "❄️ Blizzard     —  +30% XP  ·  −10% weight\n"
            "```\n"
            "```\n"
            "/fishing weather   — Check current weather and time until it changes\n"
            "```"
        ))

        c_history = Container(accent_color=BLUE)
        c_history.add_item(TextDisplay(
            "## 📜 Catch History — NEW\n"
            "```\n"
            "/fishing history\n"
            "```\n"
            "Shows your last 15 catches in a paginated list — fish name, weight, XP, coins, zone, and relative time. "
            "Escaped casts are included."
        ))

        c_zones = Container(accent_color=PURPLE)
        c_zones.add_item(TextDisplay(
            "## 🗺️ Zone Rework\n"
            "The zone progression has been rebalanced. "
            "Mythic fish now bleed in gradually from **level 30** rather than appearing as a wall at level 40. "
            "Void Rift no longer locks out all lower tiers.\n\n"
            "```\n"
            "Dreamscape Lake  (Lv 30)  — rare 35%  · epic 40%  · legendary 22%  · mythic  3%\n"
            "Ancient River    (Lv 35)  — rare 18%  · epic 43%  · legendary 30%  · mythic  9%\n"
            "Forgotten Shore  (Lv 40)  — epic 28%  · legendary 47%             · mythic 25%\n"
            "Abyssal Trench   (Lv 45)  — epic 12%  · legendary 45%             · mythic 43%\n"
            "Void Rift        (Lv 50)  — epic 12%  · legendary 50%             · mythic 38%\n"
            "```\n"
            "Void Rift now contains three epic species alongside its legendary and mythic pool. "
            "The jump from Abyssal Trench to Void Rift is a step up, not a cliff."
        ))

        c_changes = Container(accent_color=ORANGE)
        c_changes.add_item(TextDisplay(
            "## Changes\n"
            "**XP curve steepened** — The level XP formula exponent raised from 1.6 to 2.0. "
            "Mid and late levels now require significantly more XP.\n\n"
            "**Leaderboard accounts for prestige** — Ranked by `prestige × max level XP + current XP`. "
            "A Prestige 2 player at level 1 correctly outranks a Prestige 0 player at level 99. "
            "Badges show `P{n} Lv. {x}`.\n\n"
            "**Zone sanity check** — If you're in a zone above your current level after a prestige reset, "
            "you'll be silently moved back to Novice Pond.\n\n"
            "**Repair cost scales with rod tier** — `25% + tier × 7%` of the rod's price per full repair.\n\n"
            "**Crew Spirit buff now usable** — Previously invisible in `/fishing use` autocomplete. Fixed.\n\n"
            "**Cooldown message is ephemeral** — \"Your line is still settling\" is now properly ephemeral.\n\n"
            "**`/fishing zones` and `/fishing shop` are ephemeral** — Keeps the channel clean."
        ))

        c_footer = Container(accent_color=ORANGE)
        c_footer.add_item(TextDisplay(
            "-# Questions? Check /fishing guide for a full mechanics breakdown."
        ))

        class _Update2View(LayoutView):
            def __init__(self):
                super().__init__(timeout=None)
                for c in [c_header, c_durability, c_escape, c_night,
                           c_weather, c_history, c_zones, c_changes, c_footer]:
                    self.add_item(c)

        await interaction.channel.send(view=_Update2View())
        await interaction.followup.send("Posted.", ephemeral=True)

    async def _post_patchnote_update3(self, interaction: Interaction) -> None:
        """Post the Update 3 patch note."""
        await interaction.response.defer(ephemeral=True)

        GREEN  = Color(0x2ECC71)
        RED    = Color(0xE74C3C)
        BLUE   = Color(0x3498DB)
        PURPLE = Color(0x9B59B6)
        ORANGE = Color(0xE67E22)

        c_header = Container(accent_color=GREEN)
        c_header.add_item(TextDisplay(
            "# 🎣 Fishing — Update 3\n"
            "Boss fights are now a real challenge, your inventory won't overwhelm you, "
            "and two new endgame zones are on the horizon."
        ))

        c_bosses = Container(accent_color=RED)
        c_bosses.add_item(TextDisplay(
            "## ⚔️ Boss Difficulty Overhaul\n"
            "Sea bosses were far too easy — spamming the Attack button could kill them in seconds. "
            "Both HP and fight windows have been drastically increased.\n\n"
            "```\n"
            "Saltjaw the Ancient   120 HP  →    600 HP  ·  5 min  → 10 min\n"
            "The Kraken            280 HP  →  2,000 HP  ·  7 min  → 15 min\n"
            "Void Leviathan        500 HP  →  6,000 HP  · 10 min  → 25 min\n"
            "```\n"
            "**Attack cooldown added** — each player now has a **20-second cooldown** between attacks. "
            "Coordinate with your crew — the more anglers involved, the faster it dies.\n\n"
            "Damage still scales with your **rod tier**, **hook tier**, and **prestige level**. "
            "Upgrade before hunting."
        ))

        c_inventory = Container(accent_color=BLUE)
        c_inventory.add_item(TextDisplay(
            "## 🎒 Inventory Redesign\n"
            "The inventory was a single wall of text that got unreadable with a full bag. "
            "It's been completely rebuilt.\n\n"
            "**Two tabs:**\n"
            "- **⚙️ Gear** — all 9 equipped slots at a glance\n"
            "- **📦 Bag** — your stored items, paginated (8 per page)\n\n"
            "**Bag features:**\n"
            "- Category filter: All / Equipment / Consumables\n"
            "- ◀ / ▶ page navigation\n"
            "- Equip dropdown always visible regardless of current filter"
        ))

        c_zones = Container(accent_color=PURPLE)
        c_zones.add_item(TextDisplay(
            "## 🗺️ New Endgame Zones — Coming Soon\n"
            "Two new zones are in development to fill the Level 50–100 gap.\n\n"
            "```\n"
            "The Shattered Shoal  (Lv 60)  — Fractured crystal seabed, epic & legendary fish\n"
            "The Aether Depths    (Lv 75)  — Celestial deep sea, legendary & mythic fish\n"
            "```\n"
            "Each zone introduces exclusive fish, new achievements, and milestone titles. "
            "More details when they release."
        ))

        c_fixes = Container(accent_color=ORANGE)
        c_fixes.add_item(TextDisplay(
            "## 🐛 Bug Fixes\n"
            "- `/timeout add` — fixed crash from missing `parse_duration` function\n"
            "- Report cancel button — fixed 404 error when message was already deleted\n"
            "- Duplicate slash commands — fixed with `?clearglobal` + `?sync` workflow"
        ))

        c_footer = Container(accent_color=GREEN)
        c_footer.add_item(TextDisplay(
            "-# Questions? Check `/fishing guide` for a full mechanics breakdown."
        ))

        class _Update3View(LayoutView):
            def __init__(self):
                super().__init__(timeout=None)
                for c in [c_header, c_bosses, c_inventory, c_zones, c_fixes, c_footer]:
                    self.add_item(c)

        await interaction.channel.send(view=_Update3View())
        await interaction.followup.send("Posted.", ephemeral=True)

    # ── /fishing quests ────────────────────────────────────────────────────

    @fishing.command(name="quests", description="View your daily fishing quests.")
    async def quests(self, interaction: Interaction):
        uid   = str(interaction.user.id)
        today = _today()
        await db.ensure_profile(uid)

        rows = await db.get_daily_quests(uid, today)
        if not rows:
            import random as _r
            profile = await db.ensure_profile(uid)
            lv      = level_from_xp(profile["total_xp"])
            pool    = [q for q in QUEST_POOL if q.get("min_level", 1) <= lv]
            # Fallback: if somehow filtered pool is too small, use full pool
            if len(pool) < DAILY_QUEST_COUNT:
                pool = QUEST_POOL
            chosen = _r.sample(pool, min(DAILY_QUEST_COUNT, len(pool)))
            await db.assign_daily_quests(uid, today, [q["id"] for q in chosen])
            rows = await db.get_daily_quests(uid, today)

        streak = await db.get_quest_streak(uid)
        await interaction.response.send_message(
            view=QuestLayout(rows, streak, interaction.user.id), ephemeral=True,
        )

    # ── /fishing enchant ───────────────────────────────────────────────────

    @fishing.command(name="enchant", description="Enchant a gear slot for permanent bonuses.")
    async def enchant(self, interaction: Interaction):
        uid     = str(interaction.user.id)
        profile = await db.ensure_profile(uid)
        enchants = await db_social.get_enchantments(uid)
        await interaction.response.send_message(
            view=EnchantLayout(uid, enchants, profile["coins"], interaction.user.id),
            ephemeral=True,
        )

    # ── /fishing records ───────────────────────────────────────────────────

    @fishing.command(name="records", description="View the Hall of Records — server-best catches by species.")
    async def records(self, interaction: Interaction):
        recs = await db.get_all_records()
        # Sort by tier then name
        tier_order = {"common": 0, "uncommon": 1, "rare": 2, "epic": 3, "legendary": 4, "mythic": 5}
        recs.sort(key=lambda r: (
            tier_order.get(FISH.get(r["fish_id"], {}).get("tier", "common"), 0),
            FISH.get(r["fish_id"], {}).get("name", ""),
        ))
        await interaction.response.send_message(
            view=HallOfRecordsLayout(recs, interaction.guild, interaction.user.id),
            ephemeral=True,
        )

    # ── /fishing challenge ─────────────────────────────────────────────────

    @fishing.command(name="challenge", description="Challenge another fisher to a 1v1 coin duel.")
    @app_commands.describe(user="Who to challenge", coins="Coins each player stakes")
    async def challenge(self, interaction: Interaction, user: discord.Member, coins: int):
        if coins <= 0:
            await interaction.response.send_message("Stake must be positive.", ephemeral=True)
            return
        if user.id == interaction.user.id:
            await interaction.response.send_message("You can't challenge yourself.", ephemeral=True)
            return
        uid    = str(interaction.user.id)
        to_id  = str(user.id)
        profile = await db.ensure_profile(uid)
        if profile["coins"] < coins:
            await interaction.response.send_message(
                f"You need **{coins:,} coins** to stake. You have **{profile['coins']:,}**.", ephemeral=True,
            )
            return
        # Check for existing active/pending challenge
        await db_social.expire_challenges()
        existing = await db_social.get_active_challenge_for(uid)
        if existing:
            await interaction.response.send_message(
                "You're already in an active challenge!", ephemeral=True,
            )
            return
        challenge_id = str(uuid.uuid4())
        await db_social.create_challenge(challenge_id, uid, to_id, coins, str(interaction.channel_id))
        view = ChallengeAcceptView(challenge_id, interaction.user.id, user.id, coins, self)
        msg = await interaction.response.send_message(
            content=f"{user.mention}",
            embed=discord.Embed(
                title="⚔️ Fishing Challenge!",
                description=(
                    f"**{interaction.user.display_name}** challenges **{user.display_name}**!\n\n"
                    f"**Stake:** {coins:,} {e('gem_legendary')} each  ·  "
                    f"**{CHALLENGE_CASTS} casts** · highest total weight wins\n\n"
                    f"*{user.mention} — accept or decline below.*"
                ),
                color=Color(0xE74C3C),
            ),
            view=view,
        )
        # Store message id for later edits
        fetched = await interaction.original_response()
        await db_social.set_challenge_message_id(challenge_id, str(fetched.id))

    # ── /fishing tournament ────────────────────────────────────────────────

    _tournament = app_commands.Group(name="tournament", description="Fishing tournament commands.")
    fishing.add_command(_tournament)

    @_tournament.command(name="start", description="Start a fishing tournament (staff only).")
    @app_commands.describe(
        duration_mins="Duration in minutes",
        reward_coins="Coin reward for winner",
    )
    async def tournament_start(
        self, interaction: Interaction,
        duration_mins: int = 60,
        reward_coins: int = 50_000,
    ):
        if not await is_staff(interaction):
            await interaction.response.send_message("Staff only.", ephemeral=True)
            return
        if not interaction.guild:
            await interaction.response.send_message("Server-only command.", ephemeral=True)
            return
        existing = await db_social.get_active_tournament(str(interaction.guild.id))
        if existing:
            await interaction.response.send_message("A tournament is already running!", ephemeral=True)
            return
        tid = str(uuid.uuid4())
        await db_social.create_tournament(
            tid, str(interaction.guild.id), str(interaction.channel_id),
            str(interaction.user.id), duration_mins * 60, reward_coins,
        )
        c = Container(accent_color=Color(0xE74C3C))
        c.add_item(TextDisplay(
            f"# 🏆 Tournament Started!\n"
            f"Fish for **{duration_mins} minutes** — highest score wins **{reward_coins:,}** coins!\n\n"
            f"Points per catch: "
            + "  ".join(f"{TIER_LABEL[t]}: **{pts}**" for t, pts in TOURNAMENT_TIER_POINTS.items())
            + "\n\n*Use `/fish` to compete. Use `/fishing tournament status` to see standings.*"
        ))
        msg = await interaction.response.send_message(view=_Panel(c))
        fetched = await interaction.original_response()
        await db_social.set_tournament_message_id(tid, str(fetched.id))

    @_tournament.command(name="status", description="View current tournament standings.")
    async def tournament_status(self, interaction: Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Server-only command.", ephemeral=True)
            return
        t = await db_social.get_active_tournament(str(interaction.guild.id))
        if not t:
            await interaction.response.send_message("No active tournament right now.", ephemeral=True)
            return
        scores = await db_social.get_tournament_scores(t["tournament_id"], limit=10)
        await interaction.response.send_message(
            view=TournamentLayout(t, scores, interaction.guild, interaction.user.id),
            ephemeral=True,
        )

    @_tournament.command(name="end", description="Manually end the active tournament (staff only).")
    async def tournament_end(self, interaction: Interaction):
        if not await is_staff(interaction):
            await interaction.response.send_message("Staff only.", ephemeral=True)
            return
        if not interaction.guild:
            await interaction.response.send_message("Server-only command.", ephemeral=True)
            return
        t = await db_social.get_active_tournament(str(interaction.guild.id))
        if not t:
            await interaction.response.send_message("No active tournament to end.", ephemeral=True)
            return
        await self._resolve_tournament(t, interaction.channel)
        await interaction.response.send_message("Tournament ended and rewards distributed.", ephemeral=True)

    # ── /fishing crew wars ─────────────────────────────────────────────────

    @_crew.command(name="wars", description="Weekly crew XP leaderboard.")
    async def crew_wars(self, interaction: Interaction):
        week_key = date.today().strftime("%Y-W%W")
        rows     = await db_social.get_crew_weekly_leaderboard(week_key, limit=10)
        c = Container(accent_color=Color(0xE67E22))
        c.add_item(TextDisplay(f"# ⚔️ Crew Wars — Week {week_key}"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        if rows:
            medals = ["🥇", "🥈", "🥉"]
            lines  = []
            for i, row in enumerate(rows):
                medal = medals[i] if i < 3 else f"**{i+1}.**"
                lines.append(f"{medal} **{row['name']}** — {row['xp_gained']:,} XP")
            c.add_item(TextDisplay("\n".join(lines)))
        else:
            c.add_item(TextDisplay("*No crew activity yet this week.*"))
        c.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        c.add_item(TextDisplay("-# Resets each Monday. Every catch contributes crew XP."))
        await interaction.response.send_message(view=_Panel(c))

    # ── Helper: announce challenge result ──────────────────────────────────

    async def _announce_challenge_result(
        self, interaction: Interaction,
        challenge: dict, winner_id: str | None,
        p1_total: float, p2_total: float, total_pot: int,
    ) -> None:
        cid = challenge["challenger_id"]
        sid = challenge["challenged_id"]
        p1_txt = f"<@{cid}> — **{p1_total:,.2f} kg**"
        p2_txt = f"<@{sid}> — **{p2_total:,.2f} kg**"
        if winner_id:
            result_txt = f"🏆 **Winner: <@{winner_id}>** — takes **{total_pot:,}** coins!"
        else:
            result_txt = f"🤝 **Draw!** Pot split equally ({total_pot // 2:,} each)."
        c = Container(accent_color=Color(0xF1C40F))
        c.add_item(TextDisplay(f"<@{cid}> <@{sid}>\n# ⚔️ Challenge Resolved!\n{p1_txt}\n{p2_txt}\n\n{result_txt}"))
        await interaction.channel.send(view=_Panel(c))

    # ── Helper: resolve tournament ─────────────────────────────────────────

    async def _resolve_tournament(self, tournament: dict, channel) -> None:
        tid     = tournament["tournament_id"]
        scores  = await db_social.get_tournament_scores(tid, limit=1)
        reward  = tournament["reward_coins"]
        await db_social.end_tournament(tid)
        if not scores:
            if channel:
                await channel.send("🏁 Tournament ended — no participants.")
            return
        winner    = scores[0]
        winner_id = winner["user_id"]
        await db.ensure_profile(winner_id)
        # Award reward
        async with aiosqlite.connect(db.DB_PATH) as dbc:
            await dbc.execute(
                "UPDATE fishing_profile SET coins=coins+? WHERE user_id=?",
                (reward, winner_id),
            )
            await dbc.commit()
        if channel:
            c = Container(accent_color=Color(0xF1C40F))
            c.add_item(TextDisplay(
                f"<@{winner_id}>\n"
                f"# 🏁 Tournament Over!\n"
                f"🏆 **Winner: <@{winner_id}>** — **{winner['score']:,} pts**\n"
                f"**Prize:** {reward:,} coins awarded!"
            ))
            await channel.send(view=_Panel(c))

    # ── Admin: data wipe ──────────────────────────────────────────────────

    @fishing.command(name="wipe", description="[Owner] Wipe all fishing data and grant comp titles.")
    async def fishing_wipe(self, interaction: Interaction):
        owner_id = config.get("owner_id", 1125935493029310595)
        if interaction.user.id != owner_id:
            return await interaction.response.send_message(
                "Only the bot owner can run this command.", ephemeral=True
            )

        await interaction.response.defer(ephemeral=True, thinking=True)

        # 1. Snapshot prestige levels before wipe
        prestige_rows = await db.snapshot_prestiges()

        # 2. Wipe everything
        total_wiped = await db.wipe_all_data()

        # 3. Grant compensation titles (achievements table is now empty, re-insert)
        comp_counts = {1: 0, 2: 0}
        for row in prestige_rows:
            uid  = row["user_id"]
            p    = row["prestige"]
            if p >= 2:
                badge = "title_abyssal_chosen"
                comp_counts[2] += 1
            else:
                badge = "title_dream_drifter"
                comp_counts[1] += 1
            await db.grant_compensation_title(uid, badge)

        c = Container(accent_colour=discord.Color.red())
        c.add_item(TextDisplay(
            f"## 🗑️ Fishing Data Wiped\n"
            f"**{total_wiped:,}** profiles deleted.\n\n"
            f"**Compensation titles granted:**\n"
            f"- 🌊 **Dream Drifter** (Prestige 1): {comp_counts[1]} player(s)\n"
            f"- 🌑 **Abyssal Chosen** (Prestige 2+): {comp_counts[2]} player(s)\n\n"
            f"*Players must use `/fishing title` to equip their title.*"
        ))
        await interaction.followup.send(view=_Panel(c), ephemeral=True)

    # ── Admin: force-spawn a boss for testing ─────────────────────────────

    @app_commands.command(name="spawnboss", description="[Owner] Force-spawn a boss in this channel for testing.")
    @app_commands.describe(boss="Which boss to spawn", zone="Which zone it spawns in")
    @app_commands.choices(
        boss=[app_commands.Choice(name=b["name"], value=bid) for bid, b in BOSSES.items()],
        zone=[app_commands.Choice(name=z["name"],  value=zid) for zid, z in ZONES.items()],
    )
    async def spawnboss(self, interaction: Interaction, boss: str, zone: str):
        owner_id = config.get("owner_id", 1125935493029310595)
        if interaction.user.id != owner_id:
            return await interaction.response.send_message(
                "Only the bot owner can use this command.", ephemeral=True
            )
        await interaction.response.defer(ephemeral=True, thinking=True)

        guild_id = str(interaction.guild_id) if interaction.guild_id else "0"
        boss_def  = BOSSES.get(boss)
        if not boss_def:
            return await interaction.followup.send("Unknown boss.", ephemeral=True)

        fight_id = str(uuid.uuid4())
        await db.create_boss_fight(
            fight_id, boss, zone, boss_def["hp"], boss_def["timeout"],
            guild_id, str(interaction.channel_id),
        )
        view = BossFightLayout(fight_id, boss, zone)
        msg  = await interaction.channel.send(view=view)
        await db.set_boss_message_id(fight_id, str(msg.id))
        self.bot.add_view(view, message_id=msg.id)

        await interaction.followup.send(
            f"Spawned **{boss_def['name']}** in **{ZONES[zone]['name']}** → fight ID `{fight_id}`",
            ephemeral=True,
        )

    # ── Background task: tournament auto-end ──────────────────────────────

    @tasks.loop(minutes=1)
    async def _tournament_tick(self):
        """Auto-end tournaments that have passed their end time."""
        for guild in self.bot.guilds:
            t = await db_social.get_active_tournament(str(guild.id))
            if t and time.time() >= t["ends_at"]:
                channel_id = t.get("channel_id")
                channel    = guild.get_channel(int(channel_id)) if channel_id else None
                await self._resolve_tournament(t, channel)

    @_tournament_tick.before_loop
    async def _before_tournament_tick(self):
        await self.bot.wait_until_ready()


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

async def setup(bot: commands.Bot):
    await bot.add_cog(FishingCog(bot))
