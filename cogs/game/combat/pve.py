# cogs/game/combat/pve.py
# PvE engine:
# - Turn-based: Attack / Ability / Defend / Item (active item skills)
# - Echo assist
# - Aspect flaws (Day/Night sensitive)
# - Custom award callback for trials
# - Spell-speak for rewards

import asyncio
import json
import random
from typing import List, Dict, Any, Optional

import discord
from discord.ext import commands
from discord import Interaction, ui, ButtonStyle, Embed

from cogs.game.db.db import get_db
from cogs.game.data.balance import BASE_ENEMY_HP, DEFAULT_ABILITY_COOLDOWN
from cogs.game.core._stats import compute_player_stats
from cogs.game.ui.embeds import zone_color
from cogs.game.world.cycle import phase_now
from cogs.game.ui._spell import gained_shards, memory_obtained, echo_obtained

from importlib.resources import files as pkg_files

# ---- Content ----
ENEMIES_FS_PATH = pkg_files("cogs.game.data.content") / "enemies_forgotten_shore.json"
with open(ENEMIES_FS_PATH, "r", encoding="utf-8") as f:
    ENEMIES_FS = json.load(f)


def _clamp(v, lo, hi) -> int:
    return max(lo, min(hi, v))


async def fetch_active_echo(user_id: str) -> Optional[dict]:
    async with get_db() as db:
        row = await (await db.execute(
            """
            SELECT d.name, d.stats_json
            FROM echoes e
            JOIN echo_defs d ON e.echo_id = d.echo_id
            WHERE e.user_id=? AND e.active=1
            """,
            (user_id,)
        )).fetchone()
    if not row:
        return None
    name, sj = row
    try:
        stats = json.loads(sj or "{}")
    except Exception:
        stats = {}
    return {
        "name": name,
        "assist_min": int(stats.get("assist_min", 0)),
        "assist_max": int(stats.get("assist_max", 0)),
    }


async def gather_item_actives(user_id: str) -> List[dict]:
    """Collect active item effects from equipped Memories."""
    acts: List[dict] = []
    async with get_db() as db:
        cur = await db.execute(
            """
            SELECT m.name, m.slot, m.effect_json
            FROM inventory i
            JOIN memories m ON i.item_id = m.item_id
            WHERE i.user_id=? AND i.equipped_slot IS NOT NULL AND m.effect_json IS NOT NULL
            """,
            (user_id,)
        )
        rows = await cur.fetchall()

    for name, slot, ej in rows:
        try:
            eff = json.loads(ej or "{}")
        except Exception:
            eff = {}
        if not eff.get("active"):
            continue
        acts.append({
            "item_name": name,
            "slot": slot,
            "effect_name": eff.get("name", name),
            "type": eff.get("type", "nuke"),        # heal | nuke | shield
            "power": int(eff.get("power", 8)),      # numeric strength
            "cooldown": int(eff.get("cooldown", 3)),
            "cd": 0                                  # runtime cooldown per fight
        })
    return acts


class FightState:
    def __init__(
        self,
        player_id: str,
        enemy: dict,
        player_stats: dict,
        aspect_params: dict,
        echo: Optional[dict],
        location: str,
        item_actives: List[dict],
    ):
        self.player_id = player_id
        self.enemy = enemy
        self.ps = player_stats
        self.aspect_params = aspect_params or {}
        self.echo = echo
        self.location = location

        self.player_hp = player_stats["hp"]
        self.enemy_hp = BASE_ENEMY_HP.get(enemy["class"], 80)

        self.turn = "player"
        self.cooldowns = {"ability": 0}
        self.temp_buffs = {"atk_bonus": 0, "dodge_bonus": 0, "turns": 0}
        self.item_actives = item_actives  # list of dicts with cd tracking
        self.shield = 0                   # flat absorb for next enemy hits

        # flaw modifiers (recalc each turn)
        self.player_dmg_mult = 1.0
        self.enemy_crit_bonus = 0.0
        self.armor_mult = 1.0


def calc_player_damage(ps: dict, buff_atk: int = 0, crit_pct: float = 0.0) -> int:
    lo, hi = ps["atk_min"] + buff_atk, ps["atk_max"] + buff_atk
    dmg = random.randint(lo, hi)
    if random.random() < crit_pct:
        dmg = int(dmg * 1.75)
    return max(1, dmg)


def calc_enemy_damage(enemy: dict) -> int:
    lo, hi = enemy["stats"]["atk"]
    return random.randint(lo, hi)


def ability_effect(params: dict, state: FightState) -> str:
    """Aspect ability. Supports burst damage and temp buff. Optional self_pain."""
    a_type = params.get("ability_type", "burst_damage")
    msg = ""
    if a_type == "burst_damage":
        burst = int(params.get("burst", 18))
        state.enemy_hp = max(0, state.enemy_hp - burst)
        msg = f"**Ability** hits for **{burst}**!"
    elif a_type == "temp_buff":
        buff = params.get("buff", {"atk_bonus": 6, "dodge_bonus": 6, "turns": 2})
        state.temp_buffs = buff.copy()
        msg = f"**Ability**: +{buff.get('atk_bonus', 0)} ATK / +{buff.get('dodge_bonus', 0)}% dodge for {buff.get('turns', 2)} turns!"

    pain = int(params.get("self_pain", 0))
    if pain > 0:
        state.player_hp = max(0, state.player_hp - pain)
        msg += f" *(Pain backlash: -{pain} HP)*"
    return msg


def item_effect(act: dict, state: FightState) -> str:
    """Apply one active item effect. Returns a narrational string."""
    t = act["type"]
    p = int(act["power"])
    name = act["effect_name"]
    if t == "heal":
        before = state.player_hp
        state.player_hp = min(state.ps["hp"], state.player_hp + p)
        return f"You invoke **{name}** and recover **{state.player_hp - before} HP**."
    elif t == "nuke":
        armor = int(state.enemy["stats"].get("armor", 0))
        dealt = max(1, p - armor)
        state.enemy_hp = max(0, state.enemy_hp - dealt)
        return f"You invoke **{name}** and scorch the foe for **{dealt}**."
    elif t == "shield":
        state.shield += p
        return f"You invoke **{name}** and conjure a barrier (**{p}** absorb)."
    return f"You invoke **{name}**, but nothing happens…"


def tempbuff_tick(state: FightState):
    tb = state.temp_buffs
    if tb.get("turns", 0) > 0:
        tb["turns"] -= 1
        if tb["turns"] <= 0:
            state.temp_buffs = {"atk_bonus": 0, "dodge_bonus": 0, "turns": 0}


def items_cd_tick(state: FightState):
    for act in state.item_actives:
        if act["cd"] > 0:
            act["cd"] -= 1


def echo_assist(state: FightState) -> str:
    if not state.echo:
        return ""
    lo, hi = state.echo.get("assist_min", 0), state.echo.get("assist_max", 0)
    if hi <= 0:
        return ""
    dmg = random.randint(lo, hi)
    state.enemy_hp = max(0, state.enemy_hp - dmg)
    return f"\n{state.echo['name']} **assists** for **{dmg}**."


def apply_flaws(state: FightState):
    """Applies simple flaw modifiers from aspect params."""
    params = state.aspect_params or {}
    flaw = (params.get("flaw_rule") or "").lower()
    phase = phase_now()
    # Reset each tick
    state.player_dmg_mult = 1.0
    state.enemy_crit_bonus = 0.0
    state.armor_mult = 1.0

    # Sun’s Scorn: day penalties to offense
    if "day" in flaw and "sun" in flaw and phase == "day":
        state.player_dmg_mult *= 0.85

    # Beacon of Prey: enemies more likely to crit (+10%)
    if "aggro" in flaw or "crit" in flaw:
        state.enemy_crit_bonus += 0.10

    # Blood Frenzy: at <30% HP, -10% DEF
    if "30%" in flaw or "frenzy" in flaw:
        if state.player_hp <= int(0.3 * state.ps["hp"]):
            state.armor_mult *= 0.90


class CombatView(discord.ui.View):
    def __init__(self, state: FightState, award_cb, use_followup: bool):
        super().__init__(timeout=180)
        self.s = state
        self.award_cb = award_cb
        self.use_followup = use_followup
        # Anti double-click / race protection
        self._lock = asyncio.Lock()
        self.finished = False
        self.paid = False

    def _items_summary(self) -> Optional[str]:
        if not self.s.item_actives:
            return None
        parts = []
        for a in self.s.item_actives:
            parts.append(f"{a['effect_name']} (CD {a['cd']}/{a['cooldown']})")
        return " • ".join(parts)

    def make_embed(self):
        enemy = self.s.enemy
        emax = BASE_ENEMY_HP.get(enemy["class"], 80)
        ebar_w = int(16 * _clamp(self.s.enemy_hp, 0, emax) / emax)
        pbar_w = int(16 * _clamp(self.s.player_hp, 0, self.s.ps["hp"]) / self.s.ps["hp"])
        ebar = "▓" * ebar_w + "░" * (16 - ebar_w)
        pbar = "▓" * pbar_w + "░" * (16 - pbar_w)
        emb = discord.Embed(
            title=f"Encounter: {enemy['name']} [{enemy['class']}]",
            color=zone_color(self.s.location),
        )
        emb.add_field(name="Your HP", value=f"`{self.s.player_hp}/{self.s.ps['hp']}`\n{pbar}", inline=True)
        emb.add_field(name=f"{enemy['name']} HP", value=f"`{self.s.enemy_hp}/{emax}`\n{ebar}", inline=True)
        if self.s.echo:
            emb.add_field(name="Echo", value=f"**{self.s.echo['name']}** (assists each turn)", inline=False)
        items_line = self._items_summary()
        if items_line:
            emb.add_field(name="Items", value=items_line, inline=False)

        foot = f"Phase: {phase_now()}"
        if self.s.cooldowns["ability"] > 0:
            foot += f"  •  Ability CD: {self.s.cooldowns['ability']}"
        emb.set_footer(text=foot)
        return emb

    async def _edit(self, interaction: Interaction, content: Optional[str]):
        if self.use_followup and interaction.response.is_done():
            await interaction.followup.send(content=content or "", embed=self.make_embed(), view=self, ephemeral=False)
        else:
            await interaction.response.edit_message(content=content, embed=self.make_embed(), view=self)

    def disable(self):
        for c in self.children:
            if hasattr(c, 'disabled'):
                c.disabled = True

    async def conclude(self, interaction: Interaction, victory: bool):
        """Conclude fight exactly once and pay rewards at most once."""
        if self.finished:
            # already concluded; ensure buttons are disabled on the message
            try:
                self.disable()
                if interaction.response.is_done():
                    await interaction.edit_original_response(view=self)
                else:
                    await interaction.response.edit_message(view=self)
            except Exception:
                pass
            return

        self.finished = True
        self.disable()

        # Lock the UI visually first to prevent extra clicks during I/O
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(embed=self.make_embed(), view=self)
            else:
                await interaction.response.edit_message(embed=self.make_embed(), view=self)
        except Exception:
            pass

        # Pay rewards once
        if victory and not self.paid:
            self.paid = True
            try:
                await self.award_cb(interaction, True, self.s.enemy)
            except Exception:
                pass  # don't explode inside task

    async def conclude_with_message(self, interaction: Interaction, line: str):
        # Put the final line in chat (non-ephemeral if followup is used)
        try:
            if self.use_followup and interaction.response.is_done():
                await interaction.followup.send(content=line, ephemeral=True)
            else:
                await self._edit(interaction, line)
        except Exception:
            pass
        await self.conclude(interaction, True)

    async def enemy_turn(self, interaction: Interaction, preface: str = "", weaken: float = 1.0):
        if self.finished:
            return await interaction.response.send_message("The fight is already over.", ephemeral=True)

        # tick CDs + buffs
        if self.s.cooldowns["ability"] > 0:
            self.s.cooldowns["ability"] -= 1
        tempbuff_tick(self.s)
        items_cd_tick(self.s)
        apply_flaws(self.s)

        # enemy attack with dodge, shield, armor, crit
        base = int(calc_enemy_damage(self.s.enemy) * weaken)
        dodge_pct = self.s.temp_buffs.get("dodge_bonus", 0) / 100.0
        if random.random() < dodge_pct:
            post = f"{preface}\nYou **dodge** the counterattack!"
        else:
            # enemy crit (5% base + flaw bonus)
            crit = 0.05 + self.s.enemy_crit_bonus
            if random.random() < crit:
                base = int(base * 1.5)
            # shield absorbs first
            absorbed = 0
            if self.s.shield > 0 and base > 0:
                absorbed = min(self.s.shield, base)
                base -= absorbed
                self.s.shield -= absorbed
            # then armor
            eff_armor = int(self.s.ps["armor"] * self.s.armor_mult)
            dmg = max(1, base - eff_armor)
            self.s.player_hp = max(0, self.s.player_hp - dmg)
            if absorbed > 0:
                post = f"{preface}\nYour barrier absorbs **{absorbed}**. Enemy hits you for **{dmg}**."
            else:
                post = f"{preface}\nEnemy hits you for **{dmg}**."

        if self.s.player_hp <= 0:
            try:
                if interaction.response.is_done():
                    await interaction.edit_original_response(content=post + " You are defeated.", embed=self.make_embed(), view=self)
                else:
                    await interaction.response.edit_message(content=post + " You are defeated.", embed=self.make_embed(), view=self)
            except Exception:
                pass
            return await self.conclude(interaction, False)

        await self._edit(interaction, post)

    # ---------------- Buttons ----------------

    @discord.ui.button(label="Attack", style=discord.ButtonStyle.primary)
    async def atk(self, interaction: Interaction, btn: discord.ui.Button):
        async with self._lock:
            if self.finished:
                return await interaction.response.send_message("The fight is already over.", ephemeral=True)
            if str(interaction.user.id) != self.s.player_id:
                return await interaction.response.send_message("Not your fight.", ephemeral=True)

            apply_flaws(self.s)
            crit = self.s.ps.get("crit_pct", 0.0)
            dmg = calc_player_damage(self.s.ps, buff_atk=self.s.temp_buffs.get("atk_bonus", 0), crit_pct=crit)
            armor = int(self.s.enemy["stats"].get("armor", 0))
            final = max(1, int((dmg - armor) * self.s.player_dmg_mult))
            self.s.enemy_hp = max(0, self.s.enemy_hp - final)
            msg = f"You strike for **{final}**."

            emsg = echo_assist(self.s)
            if emsg:
                msg += emsg

            if self.s.enemy_hp <= 0:
                return await self.conclude_with_message(interaction, msg + " Enemy defeated!")

            await self.enemy_turn(interaction, preface=msg)

    @discord.ui.button(label="Ability", style=discord.ButtonStyle.blurple)
    async def abl(self, interaction: Interaction, btn: discord.ui.Button):
        async with self._lock:
            if self.finished:
                return await interaction.response.send_message("The fight is already over.", ephemeral=True)
            if str(interaction.user.id) != self.s.player_id:
                return await interaction.response.send_message("Not your fight.", ephemeral=True)
            if self.s.cooldowns["ability"] > 0:
                return await interaction.response.send_message("Ability on cooldown.", ephemeral=True)

            apply_flaws(self.s)
            msg = ability_effect(self.s.aspect_params, self.s)
            self.s.cooldowns["ability"] = DEFAULT_ABILITY_COOLDOWN

            emsg = echo_assist(self.s)
            if emsg:
                msg += emsg

            if self.s.enemy_hp <= 0:
                return await self.conclude_with_message(interaction, msg + " Enemy defeated!")

            await self.enemy_turn(interaction, preface=msg)

    @discord.ui.button(label="Defend", style=discord.ButtonStyle.success)
    async def dfd(self, interaction: Interaction, btn: discord.ui.Button):
        async with self._lock:
            if self.finished:
                return await interaction.response.send_message("The fight is already over.", ephemeral=True)
            if str(interaction.user.id) != self.s.player_id:
                return await interaction.response.send_message("Not your fight.", ephemeral=True)

            heal = 8
            self.s.player_hp = min(self.s.ps["hp"], self.s.player_hp + heal)
            msg = f"You brace and recover **{heal} HP**."

            emsg = echo_assist(self.s)
            if emsg:
                msg += emsg

            if self.s.enemy_hp <= 0:
                return await self.conclude_with_message(interaction, msg + " Enemy defeated!")

            await self.enemy_turn(interaction, preface=msg, weaken=0.6)

    @discord.ui.button(label="Item", style=discord.ButtonStyle.secondary)
    async def item(self, interaction: Interaction, btn: discord.ui.Button):
        async with self._lock:
            if self.finished:
                return await interaction.response.send_message("The fight is already over.", ephemeral=True)
            if str(interaction.user.id) != self.s.player_id:
                return await interaction.response.send_message("Not your fight.", ephemeral=True)

            avail = [a for a in self.s.item_actives if a["cd"] <= 0]
            if not avail:
                return await interaction.response.send_message("No item skills ready.", ephemeral=True)

            act = avail[0]  # v1: auto-use first ready; TODO: chooser UI
            msg = item_effect(act, self.s)
            act["cd"] = act["cooldown"]

            emsg = echo_assist(self.s)
            if emsg:
                msg += emsg

            if self.s.enemy_hp <= 0:
                return await self.conclude_with_message(interaction, msg + " Enemy defeated!")

            await self.enemy_turn(interaction, preface=msg)


async def _award_default(interaction: Interaction, victory: bool, enemy: dict):
    if not victory:
        return
    lo, hi = enemy["loot"]["shards"]
    gained = random.randint(lo, hi)
    async with get_db() as db:
        await db.execute(
            "UPDATE users SET shards = shards + ? WHERE user_id=?",
            (gained, str(interaction.user.id)),
        )
        # Memory roll
        mr = enemy["loot"].get("memory_rank")
        mchance = enemy["loot"].get("memory_chance", 0.0)
        mem_txt = ""
        if mr and random.random() < mchance:
            cur = await db.execute(
                "SELECT item_id, name FROM memories WHERE rank=? ORDER BY RANDOM() LIMIT 1",
                (mr,),
            )
            row = await cur.fetchone()
            if row:
                item_id, name = row
                exists = await (await db.execute(
                    "SELECT qty FROM inventory WHERE user_id=? AND item_id=?",
                    (str(interaction.user.id), item_id)
                )).fetchone()
                if exists:
                    await db.execute(
                        "UPDATE inventory SET qty=qty+1 WHERE user_id=? AND item_id=?",
                        (str(interaction.user.id), item_id)
                    )
                else:
                    await db.execute(
                        "INSERT INTO inventory(user_id, item_id, equipped_slot, qty) VALUES (?, ?, NULL, 1)",
                        (str(interaction.user.id), item_id)
                    )
                mem_txt = "\n" + memory_obtained(name)
        # Echo roll (mapping keys to names)
        ech_key = enemy["loot"].get("echo_key")
        ech_ch = enemy["loot"].get("echo_chance", 0.0)
        echo_txt = ""
        if ech_key and random.random() < ech_ch:
            key_to_name = {
                "carapace_scavenger": "Echo: Carapace Scavenger",
                "carapace_centurion": "Echo: Carapace Centurion",
                "iron_spider": "Echo: Iron Spider",
                "stone_saint": "Echo: Stone Saint",
                "blood_fiend": "Echo: Blood Fiend",
                "corpse_eater": "Echo: Corpse Eater",
                "cursed_herald": "Echo: Cursed Herald",
                "flesh_reaver": "Echo: Flesh Reaver",
                "forsaken_knight": "Echo: Forsaken Knight",
                "carapace_demon": None,
                "soul_devouring_tree": None,
                "lord_of_the_dead": None,
            }
            ename = key_to_name.get(ech_key)
            if ename:
                row = await (await db.execute("SELECT echo_id FROM echo_defs WHERE name=?", (ename,))).fetchone()
                if row:
                    echo_id = row[0]
                    has = await (await db.execute(
                        "SELECT 1 FROM echoes WHERE user_id=? AND echo_id=?",
                        (str(interaction.user.id), echo_id)
                    )).fetchone()
                    if not has:
                        await db.execute(
                            "INSERT INTO echoes(user_id, echo_id, active) VALUES (?, ?, 0)",
                            (str(interaction.user.id), echo_id)
                        )
                        echo_txt = "\n" + echo_obtained(ename)
        await db.commit()
    await interaction.followup.send(gained_shards(gained) + mem_txt + echo_txt, ephemeral=True)


class PVE(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def fetch_aspect_params(self, user_id: str) -> dict:
        async with get_db() as db:
            row = await (await db.execute(
                "SELECT params_json FROM aspects WHERE user_id=?",
                (user_id,)
            )).fetchone()
        if not row or not row[0]:
            return {}
        try:
            return json.loads(row[0])
        except Exception:
            return {}

    async def start_fight(self, interaction: Interaction, enemy: dict, award_cb=None, use_followup: bool = False):
        user_id = str(interaction.user.id)
        params = await self.fetch_aspect_params(user_id)
        ps = await compute_player_stats(user_id)
        echo = await fetch_active_echo(user_id)
        # Get location for embed flavor
        async with get_db() as db:
            loc_row = await (await db.execute(
                "SELECT location FROM users WHERE user_id=?",
                (user_id,)
            )).fetchone()
            location = loc_row[0] if loc_row else "NQSC"
        # Collect item actives
        acts = await gather_item_actives(user_id)

        state = FightState(user_id, enemy, ps, params, echo, location, acts)
        view = CombatView(state, award_cb if award_cb else _award_default, use_followup)

        if use_followup and interaction.response.is_done():
            await interaction.followup.send(embed=view.make_embed(), view=view)
        else:
            await interaction.response.send_message(embed=view.make_embed(), view=view)


async def setup(bot: commands.Bot):
    await bot.add_cog(PVE(bot))
