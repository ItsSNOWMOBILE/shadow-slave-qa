"""constants.py — All fishing system data: fish, gear, zones, buffs, emoji helpers."""

import json
import random
from pathlib import Path

# ---------------------------------------------------------------------------
# Emoji helper
# ---------------------------------------------------------------------------

_EMOJI_PATH = Path(__file__).resolve().parent.parent.parent.parent / "assets" / "emoji_ids.json"
_EMOJI_RAW: dict = {}
if _EMOJI_PATH.exists():
    with open(_EMOJI_PATH, encoding="utf-8") as _f:
        _EMOJI_RAW = json.load(_f)


def e(name: str) -> str:
    """Return Discord emoji string <:name:id>, or '' if unknown."""
    eid = _EMOJI_RAW.get(name)
    return f"<:{name}:{eid}>" if eid else ""


# ---------------------------------------------------------------------------
# Tiers
# ---------------------------------------------------------------------------

TIER_COLOR = {
    "common":    0xAAAAAA,
    "uncommon":  0x2ECC40,
    "rare":      0x3498DB,
    "epic":      0x9B59B6,
    "legendary": 0xF1C40F,
    "mythic":    0xE74C3C,
}
TIER_GEM = {
    "common": "gem_common", "uncommon": "gem_uncommon", "rare": "gem_rare",
    "epic": "gem_epic", "legendary": "gem_legendary", "mythic": "gem_mythic",
}
TIER_LABEL = {
    "common": "Common", "uncommon": "Uncommon", "rare": "Rare",
    "epic": "Epic", "legendary": "Legendary", "mythic": "Mythic",
}

# ---------------------------------------------------------------------------
# Fish  (xp/sell are (min,max) ranges; weight in kg)
# ---------------------------------------------------------------------------

FISH: dict[str, dict] = {
    # COMMON
    "minnow":         {"name": "Minnow",          "tier": "common",    "xp": (8,15),      "sell": (5,12),      "weight": (0.05,0.3)},
    "perch":          {"name": "Perch",            "tier": "common",    "xp": (10,18),     "sell": (6,14),      "weight": (0.1,0.8)},
    "bluegill":       {"name": "Bluegill",         "tier": "common",    "xp": (9,16),      "sell": (5,12),      "weight": (0.1,0.6)},
    "roach":          {"name": "Roach",            "tier": "common",    "xp": (8,15),      "sell": (5,11),      "weight": (0.05,0.5)},
    "dace":           {"name": "Dace",             "tier": "common",    "xp": (8,14),      "sell": (5,10),      "weight": (0.05,0.4)},
    "ruffe":          {"name": "Ruffe",            "tier": "common",    "xp": (9,15),      "sell": (5,11),      "weight": (0.05,0.3)},
    "bream":          {"name": "Bream",            "tier": "common",    "xp": (10,18),     "sell": (6,14),      "weight": (0.2,1.5)},
    "tench":          {"name": "Tench",            "tier": "common",    "xp": (11,19),     "sell": (7,15),      "weight": (0.3,2.0)},
    "chub":           {"name": "Chub",             "tier": "common",    "xp": (10,17),     "sell": (6,13),      "weight": (0.2,1.2)},
    "gudgeon":        {"name": "Gudgeon",          "tier": "common",    "xp": (8,14),      "sell": (5,10),      "weight": (0.04,0.25)},
    "bleak":          {"name": "Bleak",            "tier": "common",    "xp": (7,13),      "sell": (4,9),       "weight": (0.03,0.2)},
    "sprat":          {"name": "Sprat",            "tier": "common",    "xp": (7,12),      "sell": (4,8),       "weight": (0.02,0.15)},
    "herring":        {"name": "Herring",          "tier": "common",    "xp": (9,16),      "sell": (5,12),      "weight": (0.1,0.8)},
    "anchovy":        {"name": "Anchovy",          "tier": "common",    "xp": (7,12),      "sell": (4,8),       "weight": (0.02,0.15)},
    "sardine":        {"name": "Sardine",          "tier": "common",    "xp": (8,14),      "sell": (5,10),      "weight": (0.05,0.3)},
    # UNCOMMON
    "bass":           {"name": "Bass",             "tier": "uncommon",  "xp": (35,65),     "sell": (25,55),     "weight": (0.5,4.0)},
    "pike":           {"name": "Pike",             "tier": "uncommon",  "xp": (40,70),     "sell": (30,60),     "weight": (0.5,8.0)},
    "salmon":         {"name": "Salmon",           "tier": "uncommon",  "xp": (45,75),     "sell": (35,65),     "weight": (1.0,10.0)},
    "eel":            {"name": "Eel",              "tier": "uncommon",  "xp": (38,65),     "sell": (28,58),     "weight": (0.3,3.0)},
    "catfish":        {"name": "Catfish",          "tier": "uncommon",  "xp": (42,72),     "sell": (32,62),     "weight": (1.0,15.0)},
    "carp":           {"name": "Carp",             "tier": "uncommon",  "xp": (40,70),     "sell": (30,60),     "weight": (1.0,12.0)},
    "young_sturgeon": {"name": "Young Sturgeon",   "tier": "uncommon",  "xp": (50,80),     "sell": (40,70),     "weight": (2.0,20.0)},
    "small_tuna":     {"name": "Small Tuna",       "tier": "uncommon",  "xp": (45,75),     "sell": (35,65),     "weight": (2.0,18.0)},
    "barracuda":      {"name": "Barracuda",        "tier": "uncommon",  "xp": (42,72),     "sell": (32,62),     "weight": (1.0,10.0)},
    "snapper":        {"name": "Snapper",          "tier": "uncommon",  "xp": (40,68),     "sell": (30,58),     "weight": (0.5,6.0)},
    "grouper":        {"name": "Grouper",          "tier": "uncommon",  "xp": (44,74),     "sell": (34,64),     "weight": (1.0,20.0)},
    "tarpon":         {"name": "Tarpon",           "tier": "uncommon",  "xp": (48,78),     "sell": (38,68),     "weight": (5.0,50.0)},
    # RARE
    "golden_koi":     {"name": "Golden Koi",       "tier": "rare",      "xp": (140,240),   "sell": (140,280),   "weight": (1.0,8.0)},
    "silver_salmon":  {"name": "Silver Salmon",    "tier": "rare",      "xp": (150,250),   "sell": (150,300),   "weight": (2.0,15.0)},
    "shadow_trout":   {"name": "Shadow Trout",     "tier": "rare",      "xp": (145,245),   "sell": (145,290),   "weight": (1.0,8.0)},
    "phantom_eel":    {"name": "Phantom Eel",      "tier": "rare",      "xp": (155,255),   "sell": (155,310),   "weight": (0.5,5.0)},
    "crystal_bass":   {"name": "Crystal Bass",     "tier": "rare",      "xp": (160,260),   "sell": (160,320),   "weight": (1.0,6.0)},
    "iron_carp":      {"name": "Iron Carp",        "tier": "rare",      "xp": (145,235),   "sell": (145,285),   "weight": (3.0,25.0)},
    "thunder_pike":   {"name": "Thunder Pike",     "tier": "rare",      "xp": (165,265),   "sell": (165,330),   "weight": (2.0,15.0)},
    "crimson_sturgeon":{"name":"Crimson Sturgeon", "tier": "rare",      "xp": (170,270),   "sell": (170,340),   "weight": (5.0,50.0)},
    "deep_angler":    {"name": "Deep Angler",      "tier": "rare",      "xp": (175,275),   "sell": (175,350),   "weight": (0.5,5.0)},
    "ancient_perch":  {"name": "Ancient Perch",    "tier": "rare",      "xp": (160,260),   "sell": (160,320),   "weight": (0.5,4.0)},
    "storm_shark":    {"name": "Storm Shark",      "tier": "rare",      "xp": (180,280),   "sell": (180,360),   "weight": (20.0,150.0)},
    "dream_salmon":   {"name": "Dream Salmon",     "tier": "rare",      "xp": (165,265),   "sell": (165,330),   "weight": (2.0,12.0)},
    # EPIC
    "void_serpent":         {"name": "Void Serpent",          "tier": "epic", "xp": (550,900),  "sell": (750,1500),  "weight": (5.0,40.0)},
    "eclipse_tuna":         {"name": "Eclipse Tuna",          "tier": "epic", "xp": (580,950),  "sell": (800,1600),  "weight": (30.0,200.0)},
    "lunar_marlin":         {"name": "Lunar Marlin",          "tier": "epic", "xp": (600,970),  "sell": (820,1640),  "weight": (20.0,150.0)},
    "nightmare_shark":      {"name": "Nightmare Shark",       "tier": "epic", "xp": (620,980),  "sell": (850,1700),  "weight": (50.0,400.0)},
    "spectral_eel":         {"name": "Spectral Eel",          "tier": "epic", "xp": (570,920),  "sell": (780,1560),  "weight": (2.0,15.0)},
    "ancient_dragon_carp":  {"name": "Ancient Dragon Carp",   "tier": "epic", "xp": (630,990),  "sell": (860,1720),  "weight": (10.0,80.0)},
    "abyssal_pike":         {"name": "Abyssal Pike",          "tier": "epic", "xp": (610,975),  "sell": (840,1680),  "weight": (5.0,40.0)},
    "shadow_leviathan_young":{"name":"Shadow Leviathan (Young)","tier":"epic","xp": (650,1000), "sell": (890,1780),  "weight": (30.0,250.0)},
    "storm_titan":          {"name": "Storm Titan",           "tier": "epic", "xp": (660,1010), "sell": (900,1800),  "weight": (100.0,800.0)},
    "soul_catfish":         {"name": "Soul Catfish",          "tier": "epic", "xp": (590,960),  "sell": (810,1620),  "weight": (5.0,50.0)},
    # LEGENDARY
    "leviathans_spawn":  {"name": "Leviathan's Spawn", "tier": "legendary", "xp": (2200,4000), "sell": (4500,9000),   "weight": (200.0,2000.0)},
    "void_whale":        {"name": "Void Whale",        "tier": "legendary", "xp": (2500,4200), "sell": (5000,10000),  "weight": (500.0,5000.0)},
    "shadow_dragon_eel": {"name": "Shadow Dragon Eel", "tier": "legendary", "xp": (2300,4100), "sell": (4700,9400),   "weight": (50.0,500.0)},
    "the_dreamer":       {"name": "The Dreamer",       "tier": "legendary", "xp": (2800,4500), "sell": (5500,11000),  "weight": (100.0,1000.0)},
    "abyss_guardian":    {"name": "Abyss Guardian",   "tier": "legendary", "xp": (2600,4300), "sell": (5200,10400),  "weight": (1000.0,10000.0)},
    "forgotten_titan":   {"name": "Forgotten Titan",  "tier": "legendary", "xp": (2700,4400), "sell": (5400,10800),  "weight": (2000.0,20000.0)},
    "eclipse_sovereign": {"name": "Eclipse Sovereign","tier": "legendary", "xp": (3000,4800), "sell": (6000,12000),  "weight": (300.0,3000.0)},
    # MYTHIC
    "the_nameless":   {"name": "The Nameless",   "tier": "mythic", "xp": (4000,7000),  "sell": (40000,80000),   "weight": (1000.0,99999.0)},
    "abyss_sovereign":{"name": "Abyss Sovereign","tier": "mythic", "xp": (5000,9000),  "sell": (50000,100000),  "weight": (10000.0,999999.0)},
    "world_devourer": {"name": "World Devourer", "tier": "mythic", "xp": (6000,11000), "sell": (70000,140000),  "weight": (100000.0,9999999.0)},
    "the_first_fish": {"name": "The First Fish", "tier": "mythic", "xp": (8000,15000), "sell": (100000,200000), "weight": (1.0,9999999.0)},
    # EPIC — Shattered Shoal & Aether Depths
    "coral_titan":  {"name": "Coral Titan",  "tier": "epic", "xp": (680,1040), "sell": (920,1840),  "weight": (50.0,400.0)},
    "shard_serpent":{"name": "Shard Serpent","tier": "epic", "xp": (660,1020), "sell": (900,1800),  "weight": (5.0,50.0)},
    "shard_herald": {"name": "Shard Herald", "tier": "epic", "xp": (640,1000), "sell": (880,1760),  "weight": (2.0,20.0)},
    # LEGENDARY — Shattered Shoal & Aether Depths
    "prismatic_ray":      {"name": "Prismatic Ray",      "tier": "legendary", "xp": (3100,5000), "sell": (6500,13000),  "weight": (200.0,2000.0)},
    "aether_leviathan":   {"name": "Aether Leviathan",   "tier": "legendary", "xp": (3300,5400), "sell": (7000,14000),  "weight": (500.0,5000.0)},
    "celestial_marlin":   {"name": "Celestial Marlin",   "tier": "legendary", "xp": (3500,5800), "sell": (7500,15000),  "weight": (100.0,1000.0)},
    # MYTHIC — Shattered Shoal & Aether Depths
    "the_echo":      {"name": "The Echo",      "tier": "mythic", "xp": (7000,13000),  "sell": (90000,180000),  "weight": (0.1,999.0)},
    "void_patriarch":{"name": "Void Patriarch","tier": "mythic", "xp": (10000,18000), "sell": (130000,260000), "weight": (100000.0,9999999.0)},
}

TOTAL_FISH = len(FISH)  # 68

# Rewards granted the first time a player completes every fish in a tier.
# Keys match tier names; "full" fires when all 60 are discovered.
CODEX_TIER_REWARDS: dict[str, dict] = {
    "common":    {"coins": 500,       "xp": 2_000,      "badge": "badge_codex_common"},
    "uncommon":  {"coins": 3_000,     "xp": 8_000,      "badge": "badge_codex_uncommon"},
    "rare":      {"coins": 15_000,    "xp": 40_000,     "badge": "badge_codex_rare"},
    "epic":      {"coins": 75_000,    "xp": 180_000,    "badge": "badge_codex_epic"},
    "legendary": {"coins": 350_000,   "xp": 750_000,    "badge": "badge_codex_legendary"},
    "mythic":    {"coins": 2_000_000, "xp": 3_000_000,  "badge": "badge_codex_mythic"},
    "full":      {"coins": 8_000_000, "xp": 10_000_000, "badge": "badge_full_codex",
                  "title": "title_true_angler"},
}

# ---------------------------------------------------------------------------
# Enchantments
# ---------------------------------------------------------------------------

ENCHANT_SLOTS = {"rod", "reel", "line", "hook", "vest"}

ENCHANT_TIERS: dict[int, dict] = {
    1: {"cost": 8_000,  "pct_range": (0.02, 0.04), "cd_range": (0.5, 1.0),  "label": "Minor"},
    2: {"cost": 25_000, "pct_range": (0.04, 0.07), "cd_range": (1.0, 2.0),  "label": "Major"},
    3: {"cost": 60_000, "pct_range": (0.07, 0.12), "cd_range": (2.0, 4.0),  "label": "Grand"},
}

ENCHANT_BONUS_TYPES: list[dict] = [
    {"id": "xp_pct",   "name": "XP Surge",    "desc": "+% XP per catch"},
    {"id": "sell_pct", "name": "Lucky Haul",   "desc": "+% coin value per catch"},
    {"id": "rare_pct", "name": "Attunement",   "desc": "+% rare+ fish chance"},
    {"id": "cd_secs",  "name": "Swift Cast",   "desc": "−s cast cooldown"},
]

ENCHANT_SUCCESS_RATE  = 0.65
ENCHANT_FAIL_RATE     = 0.25
ENCHANT_BACKFIRE_RATE = 0.10   # lose coins AND clear the slot's existing enchant

# ---------------------------------------------------------------------------
# Competitive / Social
# ---------------------------------------------------------------------------

# Points awarded per tier catch during a tournament
TOURNAMENT_TIER_POINTS: dict[str, int] = {
    "common":    1,
    "uncommon":  3,
    "rare":      8,
    "epic":      20,
    "legendary": 50,
    "mythic":    150,
}

CHALLENGE_CASTS   = 3    # casts each player gets in a 1v1
CHALLENGE_TIMEOUT = 600  # seconds to accept + complete a challenge

# ---------------------------------------------------------------------------
# Gear
# ---------------------------------------------------------------------------

RODS: dict[str, dict] = {
    "rod_driftwood":      {"name": "Driftwood Rod",   "tier": 1, "xp_mult": 1.00, "price": 0,      "max_dur": 40,  "desc": "A humble rod carved from driftwood."},
    "rod_iron":           {"name": "Iron Rod",         "tier": 2, "xp_mult": 1.15, "price": 500,    "max_dur": 55,  "desc": "Solid iron construction. Reliable."},
    "rod_reinforced":     {"name": "Reinforced Rod",   "tier": 3, "xp_mult": 1.30, "price": 2000,   "max_dur": 70,  "desc": "Riveted steel bands for extra strength."},
    "rod_shadow":         {"name": "Shadow Rod",       "tier": 4, "xp_mult": 1.50, "price": 6000,   "max_dur": 90,  "desc": "Infused with shadow energy."},
    "rod_enchanted":      {"name": "Enchanted Rod",    "tier": 5, "xp_mult": 1.75, "price": 15000,  "max_dur": 110, "desc": "Arcane runes etched along the shaft."},
    "rod_void":           {"name": "Void Rod",         "tier": 6, "xp_mult": 2.00, "price": 40000,  "max_dur": 135, "desc": "Forged from void material. Stars visible inside."},
    "rod_anglers_legacy": {"name": "Angler's Legacy",  "tier": 7, "xp_mult": 2.50, "price": 100000, "max_dur": 160, "desc": "The pinnacle of fishing craftsmanship."},
}
REELS: dict[str, dict] = {
    "reel_basic":     {"name": "Basic Reel",     "tier": 1, "cooldown": 30, "price": 0,     "desc": "Gets the job done."},
    "reel_fast":      {"name": "Fast Reel",      "tier": 2, "cooldown": 25, "price": 400,   "desc": "Lightweight design for quicker retrieval."},
    "reel_precision": {"name": "Precision Reel", "tier": 3, "cooldown": 22, "price": 1800,  "desc": "Fine-tuned for perfect tension control."},
    "reel_enchanted": {"name": "Enchanted Reel", "tier": 4, "cooldown": 18, "price": 6000,  "desc": "Magical gears spin without friction."},
    "reel_void":      {"name": "Void Reel",      "tier": 5, "cooldown": 12, "price": 25000, "desc": "Bends spacetime. Casts before you decide."},
}
LINES: dict[str, dict] = {
    "line_thin":        {"name": "Thin Line",        "tier": 1, "escape_reduction": 0.00, "price": 0,     "desc": "Basic nylon. Snaps under pressure."},
    "line_braided":     {"name": "Braided Line",     "tier": 2, "escape_reduction": 0.03, "price": 300,   "desc": "Multi-strand weave. More durable."},
    "line_heavy":       {"name": "Heavy Line",       "tier": 3, "escape_reduction": 0.06, "price": 1200,  "desc": "Thick and tough. Rarely snaps."},
    "line_void_weave":  {"name": "Void Weave",       "tier": 4, "escape_reduction": 0.10, "price": 5000,  "desc": "Woven from void material."},
    "line_unbreakable": {"name": "Unbreakable Line", "tier": 5, "escape_reduction": 0.15, "price": 20000, "desc": "Divine thread. Nothing escapes."},
}
HOOKS: dict[str, dict] = {
    "hook_basic":     {"name": "Basic Hook",     "tier": 1, "catch_bonus": 0.00, "price": 0,     "desc": "Simple and functional."},
    "hook_sharp":     {"name": "Sharp Hook",     "tier": 2, "catch_bonus": 0.04, "price": 250,   "desc": "Precision-ground tip. Better hooking."},
    "hook_barbed":    {"name": "Barbed Hook",    "tier": 3, "catch_bonus": 0.08, "price": 1000,  "desc": "Multiple barbs. Fish rarely slip off."},
    "hook_enchanted": {"name": "Enchanted Hook", "tier": 4, "catch_bonus": 0.13, "price": 4000,  "desc": "Arcane runes ensure a solid set."},
    "hook_void":      {"name": "Void Hook",      "tier": 5, "catch_bonus": 0.20, "price": 18000, "desc": "A rift forms at the tip."},
}
TACKLE_BOXES: dict[str, dict] = {
    "tackle_basic":  {"name": "Basic Tackle Box",  "tier": 1, "bait_bonus": 0.00, "price": 200,   "desc": "Simple plastic box."},
    "tackle_angler": {"name": "Angler's Box",      "tier": 2, "bait_bonus": 0.05, "price": 1500,  "desc": "Leather-bound with brass clasps."},
    "tackle_expert": {"name": "Expert Tackle Box", "tier": 3, "bait_bonus": 0.10, "price": 5000,  "desc": "Multiple compartments."},
    "tackle_shadow": {"name": "Shadow Box",        "tier": 4, "bait_bonus": 0.17, "price": 12000, "desc": "Baits stay perfectly fresh."},
    "tackle_void":   {"name": "Void Tackle Box",   "tier": 5, "bait_bonus": 0.25, "price": 35000, "desc": "Infinite compartments."},
}
VESTS: dict[str, dict] = {
    "vest_basic":  {"name": "Basic Vest",  "tier": 1, "xp_mult": 1.00, "sell_mult": 1.00, "price": 300,   "desc": "Standard fisherman's vest."},
    "vest_angler": {"name": "Angler Vest", "tier": 2, "xp_mult": 1.10, "sell_mult": 1.05, "price": 2000,  "desc": "Quality stitching and many pockets."},
    "vest_expert": {"name": "Expert Vest", "tier": 3, "xp_mult": 1.20, "sell_mult": 1.10, "price": 7000,  "desc": "Technical fabrics, waterproof."},
    "vest_shadow": {"name": "Shadow Vest", "tier": 4, "xp_mult": 1.35, "sell_mult": 1.20, "price": 20000, "desc": "Shadow energy seeping from pockets."},
    "vest_void":   {"name": "Void Vest",   "tier": 5, "xp_mult": 1.55, "sell_mult": 1.35, "price": 60000, "desc": "Galaxy pattern in the fabric."},
}
BOATS: dict[str, dict] = {
    "boat_rowboat":        {"name": "Rowboat",          "tier": 1, "zone_access": 1, "price": 800,   "desc": "Simple wooden rowboat with oars."},
    "boat_vessel":         {"name": "Fishing Vessel",   "tier": 2, "zone_access": 2, "price": 8000,  "desc": "Motor, poles mounted, professional."},
    "boat_shadow_galleon": {"name": "Shadow Galleon",   "tier": 3, "zone_access": 3, "price": 80000, "desc": "Dark imposing galleon with void sails."},
}

ALL_GEAR: dict[str, dict] = {}
for _d in [RODS, REELS, LINES, HOOKS, TACKLE_BOXES, VESTS, BOATS]:
    ALL_GEAR.update(_d)
# Crew shop gear is merged in after CREW_SHOP is defined (see bottom of file)

GEAR_SLOT = {}
for _k in RODS:        GEAR_SLOT[_k] = "rod"
for _k in REELS:       GEAR_SLOT[_k] = "reel"
for _k in LINES:       GEAR_SLOT[_k] = "line"
for _k in HOOKS:       GEAR_SLOT[_k] = "hook"
for _k in TACKLE_BOXES:GEAR_SLOT[_k] = "tackle_box"
for _k in VESTS:       GEAR_SLOT[_k] = "vest"
for _k in BOATS:       GEAR_SLOT[_k] = "boat"

# ---------------------------------------------------------------------------
# Consumables
# ---------------------------------------------------------------------------

BAITS: dict[str, dict] = {
    "bait_earthworm":    {"name": "Earthworm",      "price": 10,   "tier_weights": {"common": 0.15, "uncommon": 0.05},                            "desc": "Classic bait. Common fish love it."},
    "bait_grub":         {"name": "Grub",            "price": 25,   "tier_weights": {"uncommon": 0.08, "rare": 0.04},                              "desc": "Bigger fish can't resist."},
    "bait_cricket":      {"name": "Cricket",         "price": 20,   "tier_weights": {"uncommon": 0.12},                                            "desc": "Great for surface fish."},
    "bait_glowworm":     {"name": "Glowworm",        "price": 80,   "tier_weights": {"rare": 0.08, "epic": 0.04},                                  "desc": "Attracts rare fish in dark waters."},
    "bait_spirit_lure":  {"name": "Spirit Lure",     "price": 200,  "tier_weights": {"epic": 0.08, "legendary": 0.02},                             "desc": "Ghostly lure for ethereal fish."},
    "bait_dreamworm":    {"name": "Dreamworm",       "price": 500,  "tier_weights": {"rare": 0.05, "epic": 0.10, "legendary": 0.05},               "desc": "Shimmers with dream energy."},
    "bait_void_fragment":{"name": "Void Fragment",   "price": 6_000,  "tier_weights": {"epic": 0.05, "legendary": 0.10, "mythic": 0.01},             "desc": "A dangerous shard of void."},
    "bait_mythic_lure":  {"name": "Mythic Lure",     "price": 40_000, "tier_weights": {"legendary": 0.08, "mythic": 0.03},                           "desc": "Golden divine lure. For the chosen few."},
}
LURES: dict[str, dict] = {
    "lure_golden_spinner": {"name": "Golden Spinner", "price": 10_000, "sell_bonus": 0.15, "xp_bonus": 0.00, "rare_bonus": 0.00, "cd_reduction": 0, "desc": "+15% sell price."},
    "lure_xp_orb":         {"name": "XP Orb",         "price": 12_000, "sell_bonus": 0.00, "xp_bonus": 0.20, "rare_bonus": 0.00, "cd_reduction": 0, "desc": "+20% XP per catch."},
    "lure_lucky_charm":    {"name": "Lucky Charm",    "price": 20_000, "sell_bonus": 0.00, "xp_bonus": 0.00, "rare_bonus": 0.05, "cd_reduction": 0, "desc": "+5% rare+ chance."},
    "lure_frenzy":         {"name": "Frenzy Lure",    "price": 15_000, "sell_bonus": 0.00, "xp_bonus": 0.00, "rare_bonus": 0.03, "cd_reduction": 3, "desc": "-3s cooldown, +3% rare chance."},
}
BUFFS: dict[str, dict] = {
    "buff_fishers_flask":     {"name": "Fisher's Flask",   "price": 2_000, "duration": 3600, "xp_bonus": 0.20, "sell_bonus": 0.00, "rare_bonus": 0.00, "protect_line": False, "desc": "+20% XP for 1 hour."},
    "buff_golden_maggot":     {"name": "Golden Maggot",    "price": 2_000, "duration": 3600, "xp_bonus": 0.00, "sell_bonus": 0.20, "rare_bonus": 0.00, "protect_line": False, "desc": "+20% sell price for 1 hour."},
    "buff_lucky_charm_bait":  {"name": "Lucky Charm Bait", "price": 4_000, "duration": 3600, "xp_bonus": 0.00, "sell_bonus": 0.00, "rare_bonus": 0.10, "protect_line": False, "desc": "+10% rare+ chance for 1 hour."},
    "buff_protection_scroll": {"name": "Protection Scroll","price": 1_000, "duration": 3600, "xp_bonus": 0.00, "sell_bonus": 0.00, "rare_bonus": 0.00, "protect_line": True,  "desc": "No line breaks for 1 hour."},
}

ALL_CONSUMABLES: dict[str, dict] = {}
ALL_CONSUMABLES.update(BAITS)
ALL_CONSUMABLES.update(LURES)
ALL_CONSUMABLES.update(BUFFS)
# Crew shop items registered after CREW_SHOP dict is defined — see _register_crew_shop()

# ---------------------------------------------------------------------------
# Zones  (boat_required: 0=none, 1=rowboat, 2=vessel, 3=shadow_galleon)
# ---------------------------------------------------------------------------

ZONES: dict[str, dict] = {
    "zone_novice_pond": {
        "name": "Novice Pond", "unlock_level": 1, "boat_required": 0,
        "desc": "A peaceful pond. Perfect for beginners.",
        "weights": {"common": 0.72, "uncommon": 0.26, "rare": 0.02},
        "fish": {"common": ["minnow","perch","bluegill","roach","dace","ruffe","tench","gudgeon","bream"],
                 "uncommon": ["bass","carp","young_sturgeon"], "rare": ["golden_koi"]},
    },
    "zone_river_delta": {
        "name": "River Delta", "unlock_level": 5, "boat_required": 0,
        "desc": "Where river meets sea. Diverse fish populations.",
        "weights": {"common": 0.55, "uncommon": 0.34, "rare": 0.11},
        "fish": {"common": ["minnow","perch","roach","dace","chub","gudgeon","bream","bleak","sprat","herring","anchovy","sardine"],
                 "uncommon": ["bass","pike","salmon","eel","catfish","carp"],
                 "rare": ["golden_koi","silver_salmon","phantom_eel","shadow_trout"]},
    },
    "zone_shallow_reef": {
        "name": "Shallow Reef", "unlock_level": 10, "boat_required": 1,
        "desc": "Colorful coral reefs teeming with ocean life.",
        "weights": {"common": 0.38, "uncommon": 0.42, "rare": 0.17, "epic": 0.03},
        "fish": {"common": ["anchovy","sardine","herring","sprat"],
                 "uncommon": ["small_tuna","barracuda","snapper","grouper","tarpon"],
                 "rare": ["crystal_bass","storm_shark","dream_salmon","phantom_eel"],
                 "epic": ["void_serpent"]},
    },
    "zone_nqsc_reservoir": {
        "name": "NQSC Reservoir", "unlock_level": 15, "boat_required": 0,
        "desc": "Shadow-infused underground reservoir. The water glows.",
        "weights": {"common": 0.35, "uncommon": 0.38, "rare": 0.22, "epic": 0.05},
        "fish": {"common": ["bleak","ruffe","tench","roach"],
                 "uncommon": ["eel","pike","catfish","carp"],
                 "rare": ["iron_carp","crimson_sturgeon","deep_angler","ancient_perch","shadow_trout"],
                 "epic": ["spectral_eel","soul_catfish"]},
    },
    "zone_coastal_cliffs": {
        "name": "Coastal Cliffs", "unlock_level": 20, "boat_required": 1,
        "desc": "Rocky cliffs meeting stormy seas.",
        "weights": {"uncommon": 0.32, "rare": 0.44, "epic": 0.20, "legendary": 0.04},
        "fish": {"uncommon": ["barracuda","snapper","tarpon","small_tuna"],
                 "rare": ["thunder_pike","storm_shark","iron_carp","crimson_sturgeon"],
                 "epic": ["eclipse_tuna","nightmare_shark","abyssal_pike"],
                 "legendary": ["leviathans_spawn"]},
    },
    "zone_storm_bay": {
        "name": "Storm Bay", "unlock_level": 25, "boat_required": 1,
        "desc": "A dark stormy bay. Lightning strikes the water.",
        "weights": {"uncommon": 0.20, "rare": 0.40, "epic": 0.30, "legendary": 0.10},
        "fish": {"uncommon": ["small_tuna","barracuda"],
                 "rare": ["storm_shark","thunder_pike","dream_salmon","silver_salmon"],
                 "epic": ["eclipse_tuna","nightmare_shark","storm_titan","lunar_marlin"],
                 "legendary": ["void_whale","eclipse_sovereign"]},
    },
    "zone_dreamscape_lake": {
        "name": "Dreamscape Lake", "unlock_level": 30, "boat_required": 2,
        "desc": "A surreal floating lake with an upside-down reflection.",
        "weights": {"rare": 0.365, "epic": 0.425, "legendary": 0.205, "mythic": 0.005},
        "fish": {"rare": ["dream_salmon","silver_salmon","golden_koi","phantom_eel"],
                 "epic": ["soul_catfish","lunar_marlin","ancient_dragon_carp","spectral_eel"],
                 "legendary": ["the_dreamer","forgotten_titan"],
                 "mythic": ["the_nameless"]},
    },
    "zone_ancient_river": {
        "name": "Ancient River", "unlock_level": 35, "boat_required": 2,
        "desc": "Stone-banked ancient waterway, ruins everywhere, heavy mist.",
        "weights": {"rare": 0.205, "epic": 0.475, "legendary": 0.31, "mythic": 0.01},
        "fish": {"rare": ["ancient_perch","crystal_bass","golden_koi","iron_carp"],
                 "epic": ["ancient_dragon_carp","shadow_leviathan_young","abyssal_pike","spectral_eel"],
                 "legendary": ["forgotten_titan","abyss_guardian","eclipse_sovereign"],
                 "mythic": ["abyss_sovereign"]},
    },
    "zone_forgotten_shore": {
        "name": "Forgotten Shore", "unlock_level": 40, "boat_required": 2,
        "desc": "Desolate shoreline. Something stirs below the surface.",
        "weights": {"epic": 0.365, "legendary": 0.62, "mythic": 0.015},
        "fish": {"epic": ["abyssal_pike","shadow_leviathan_young","spectral_eel","storm_titan"],
                 "legendary": ["leviathans_spawn","shadow_dragon_eel","void_whale","abyss_guardian"],
                 "mythic": ["abyss_sovereign","the_nameless"]},
    },
    "zone_abyssal_trench": {
        "name": "Abyssal Trench", "unlock_level": 45, "boat_required": 3,
        "desc": "The deepest ocean trench. Bioluminescence everywhere.",
        "weights": {"epic": 0.22, "legendary": 0.755, "mythic": 0.025},
        "fish": {"epic": ["abyssal_pike","nightmare_shark","shadow_leviathan_young"],
                 "legendary": ["void_whale","shadow_dragon_eel","abyss_guardian","eclipse_sovereign"],
                 "mythic": ["the_nameless","abyss_sovereign","world_devourer"]},
    },
    "zone_void_rift": {
        "name": "Void Rift", "unlock_level": 50, "boat_required": 3,
        "desc": "A tear in reality over dark water. Purple energy crackles.",
        "weights": {"epic": 0.16, "legendary": 0.80, "mythic": 0.04},
        "fish": {"epic": ["void_serpent","nightmare_shark","shadow_leviathan_young"],
                 "legendary": ["eclipse_sovereign","forgotten_titan","void_whale","the_dreamer"],
                 "mythic": ["the_nameless","abyss_sovereign","world_devourer"]},
    },
    "zone_shattered_shoal": {
        "name": "Shattered Shoal", "unlock_level": 60, "boat_required": 3,
        "desc": "A coastline shattered by ancient magic. Crystal spires pierce the surface and prismatic light fractures the deep.",
        "weights": {"epic": 0.35, "legendary": 0.60, "mythic": 0.05},
        "fish": {
            "epic":      ["coral_titan","shard_serpent","shard_herald","nightmare_shark","abyssal_pike","storm_titan"],
            "legendary": ["prismatic_ray","aether_leviathan","forgotten_titan","abyss_guardian","eclipse_sovereign","void_whale"],
            "mythic":    ["the_echo","the_nameless","abyss_sovereign"],
        },
    },
    "zone_aether_depths": {
        "name": "Aether Depths", "unlock_level": 75, "boat_required": 3,
        "desc": "Where sea and sky collapse into pure aether. Impossible colors flood these waters. Only the most seasoned anglers survive.",
        "weights": {"legendary": 0.65, "mythic": 0.35},
        "fish": {
            "legendary": ["celestial_marlin","aether_leviathan","prismatic_ray","eclipse_sovereign","the_dreamer","forgotten_titan"],
            "mythic":    ["void_patriarch","the_echo","the_nameless","abyss_sovereign","world_devourer","the_first_fish"],
        },
    },
    "zone_nameless_deep": {
        "name": "The Nameless Deep", "unlock_level": 60, "boat_required": 3,
        "prestige_required": 1,
        "desc": "An unknowable void ocean. Stars beneath the surface.",
        "weights": {"legendary": 0.80, "mythic": 0.20},
        "fish": {"legendary": ["void_whale","shadow_dragon_eel","eclipse_sovereign","the_dreamer","forgotten_titan"],
                 "mythic": ["the_nameless","abyss_sovereign","world_devourer","the_first_fish"]},
    },
}

ZONE_ORDER = list(ZONES.keys())

# ---------------------------------------------------------------------------
# Leveling
# ---------------------------------------------------------------------------

MAX_LEVEL = 100
PRESTIGE_COIN_COST_BASE = 25_000   # scales: prestige 0→1 = 25k, 1→2 = 50k, etc.
XP_MULT_CAP       = 5.0            # maximum combined XP multiplier
DAILY_BONUS_MULT  = 3.0            # Fish of the Day XP/coin multiplier
PRESTIGE_XP_BONUS_PCT   = 0.05    # +5% XP per prestige level (stacking)
PRESTIGE_COIN_BONUS_PCT = 0.08    # +8% coins per prestige level (stacking)

# Coins lost when a fish escapes — flat floor values (≈ minimum sell per tier)
ESCAPE_COIN_PENALTY: dict[str, int] = {
    "common":    5,
    "uncommon":  15,
    "rare":      40,
    "epic":      100,
    "legendary": 300,
    "mythic":    800,
}
# Escape penalty also scales with wealth: max(flat_floor, coins * pct)
ESCAPE_PENALTY_PCT = 0.02   # 2% of current coins

# Durability drained from the rod per catch (applied whether fish escaped or not)
DURABILITY_LOSS: dict[str, int] = {
    "common":    1,
    "uncommon":  1,
    "rare":      2,
    "epic":      3,
    "legendary": 4,
    "mythic":    6,
}
DURABILITY_LOSS_ESCAPED = 1   # drain on escape regardless of tier

# ---------------------------------------------------------------------------
# Night fishing
# ---------------------------------------------------------------------------

NIGHT_HOURS      = frozenset(range(0, 5))   # UTC 00:00–04:59
NIGHT_BONUS_MULT = 1.20                     # +20% XP and coins

# ---------------------------------------------------------------------------
# Weather
# ---------------------------------------------------------------------------

WEATHER_STATES: dict[str, dict] = {
    "clear": {
        "name": "Clear Skies", "emoji": "☀️",
        "desc": "Perfect conditions. No modifiers.",
        "xp_mult": 1.0, "coin_mult": 1.0, "weight_mult": 1.0,
    },
    "storm": {
        "name": "Stormy Seas", "emoji": "⛈️",
        "desc": "Rough weather stirs the deep. Fish are heavier and more valuable.",
        "xp_mult": 1.0, "coin_mult": 1.25, "weight_mult": 1.15,
    },
    "fog": {
        "name": "Dense Fog", "emoji": "🌫️",
        "desc": "Eerie calm sharpens your focus.",
        "xp_mult": 1.20, "coin_mult": 1.0, "weight_mult": 1.0,
    },
    "moonlit": {
        "name": "Moonlit", "emoji": "🌕",
        "desc": "The full moon draws rare fish to the surface.",
        "xp_mult": 1.10, "coin_mult": 1.15, "weight_mult": 1.0,
    },
    "heatwave": {
        "name": "Heatwave", "emoji": "🌡️",
        "desc": "Fish lurk deep but grow fat in the heat.",
        "xp_mult": 1.0, "coin_mult": 0.80, "weight_mult": 1.20,
    },
    "blizzard": {
        "name": "Blizzard", "emoji": "❄️",
        "desc": "Only the dedicated brave the cold.",
        "xp_mult": 1.30, "coin_mult": 1.0, "weight_mult": 0.90,
    },
}

# (min_seconds, max_seconds) a weather state lasts before rolling the next one
WEATHER_DURATION_SECS: tuple[int, int] = (4 * 3600, 8 * 3600)


def _dur_bar(current: int, max_dur: int, width: int = 10) -> str:
    """Return an emoji durability bar.  🟦 healthy · 🟨 warning · 🟥 critical · ⬛ empty."""
    if max_dur <= 0 or current <= 0:
        return "⬛" * width + "  💔 **BROKEN**"
    pct    = current / max_dur
    filled = max(1, round(pct * width))   # always show ≥1 block while not fully broken
    block  = "🟦" if pct > 0.60 else ("🟨" if pct > 0.30 else "🟥")
    return block * filled + "⬛" * (width - filled)


def prestige_coin_cost(current_prestige: int) -> int:
    """Coins required to reach the next prestige level.
    P0→1: 150k · P1→2: 450k · P2→3: 900k · P3→4: 1.5M (quadratic scaling)
    """
    return 75_000 * (current_prestige + 1) * (current_prestige + 2)

def _build_xp_table() -> list[int]:
    # Levels  2–20 : 50% of original  (mult=50,  easy early game)
    # Levels 21–100: multiplier scales linearly 150 → 300
    #   • lv 21  ≈ 150  (~50% harder than original 100)
    #   • lv 60  ≈ 225  (~125% harder)
    #   • lv 100 = 300  (~200% harder, brutal endgame)
    table = [0, 0]
    for lv in range(2, MAX_LEVEL + 2):
        if lv <= 20:
            mult = 50
        else:
            t    = (lv - 21) / max(1, MAX_LEVEL - 21)   # 0.0 → 1.0 over lv 21–100
            mult = int(150 + t * 150)                    # 150 → 300
        table.append(table[-1] + int(mult * (lv ** 2.0)))
    return table

XP_TABLE = _build_xp_table()


def level_from_xp(total_xp: int) -> int:
    for lv in range(MAX_LEVEL, 0, -1):
        if total_xp >= XP_TABLE[lv]:
            return lv
    return 1


def xp_progress(total_xp: int) -> tuple[int, int, int]:
    """Return (level, xp_into_level, xp_needed_for_next)."""
    lv = level_from_xp(total_xp)
    if lv >= MAX_LEVEL:
        return lv, 0, 0
    return lv, total_xp - XP_TABLE[lv], XP_TABLE[lv + 1] - XP_TABLE[lv]


# ---------------------------------------------------------------------------
# Achievements & Titles
# ---------------------------------------------------------------------------

ACHIEVEMENTS: dict[str, dict] = {
    "badge_first_cast":        {"name": "First Cast",        "desc": "Catch your very first fish."},
    "badge_century_catcher":   {"name": "Century Catcher",   "desc": "Catch 100 fish total."},
    "badge_rare_hunter":       {"name": "Rare Hunter",       "desc": "Catch 10 rare-tier fish."},
    "badge_epic_discovery":    {"name": "Epic Discovery",    "desc": "Catch your first epic fish."},
    "badge_legendary_angler":  {"name": "Legendary Angler",  "desc": "Catch 5 legendary fish."},
    "badge_void_walker":       {"name": "Void Walker",       "desc": "Fish in the Void Rift zone."},
    "badge_speed_demon":       {"name": "Speed Demon",       "desc": "Catch 10 fish within 10 minutes."},
    "badge_big_game":          {"name": "Big Game",          "desc": "Catch a fish over 500 kg."},
    "badge_server_record":     {"name": "Server Record",     "desc": "Hold a server weight record."},
    "badge_full_codex":        {"name": "Full Codex",        "desc": "Discover all 60 fish species."},
    "badge_tournament_winner": {"name": "Tournament Winner", "desc": "Win a fishing tournament."},
    "badge_hot_streak_max":    {"name": "Hot Streak Max",    "desc": "Reach a 20-catch hot streak."},
    "badge_night_fisher":      {"name": "Night Fisher",      "desc": "Catch a fish between midnight and 5 AM."},
    "badge_storm_chaser":      {"name": "Storm Chaser",      "desc": "Fish in Storm Bay."},
    "badge_prestige":          {"name": "Prestige",          "desc": "Complete your first prestige."},
    # Expedition badges
    "badge_first_expedition":  {"name": "Bon Voyage",        "desc": "Complete your first expedition."},
    "badge_expedition_master": {"name": "Expedition Master", "desc": "Complete 25 expeditions."},
    "badge_deep_voyage":       {"name": "Deep Voyage",       "desc": "Complete a 12-hour expedition."},
    # Boss badges
    "badge_boss_slayer":       {"name": "Boss Slayer",       "desc": "Defeat your first sea creature."},
    "badge_leviathan_hunter":  {"name": "Leviathan Hunter",  "desc": "Defeat 10 sea creatures."},
    "badge_solo_boss":         {"name": "Solo Victor",       "desc": "Defeat a boss entirely alone."},
    # Crew badges
    "badge_crew_founder":      {"name": "Crew Founder",      "desc": "Create a fishing crew."},
    "badge_crew_veteran":      {"name": "Crew Veteran",      "desc": "Reach crew level 10 together."},
    # Quest badges
    "badge_quest_streak_7":    {"name": "Week Warrior",      "desc": "Complete all daily quests 7 days in a row."},
    "badge_quest_completionist":{"name": "Completionist",    "desc": "Complete 100 daily quests total."},
    # Codex tier completion badges
    "badge_codex_common":    {"name": "Common Catalogue",    "desc": "Discover all 15 common fish."},
    "badge_codex_uncommon":  {"name": "Uncommon Catalogue",  "desc": "Discover all 12 uncommon fish."},
    "badge_codex_rare":      {"name": "Rare Catalogue",      "desc": "Discover all 12 rare fish."},
    "badge_codex_epic":      {"name": "Epic Catalogue",      "desc": "Discover all 13 epic fish."},
    "badge_codex_legendary": {"name": "Legendary Catalogue", "desc": "Discover all 10 legendary fish."},
    "badge_codex_mythic":    {"name": "Mythic Catalogue",    "desc": "Discover all 6 mythic fish."},
    # Endgame zone badges
    "badge_shattered":       {"name": "Crystal Diver",       "desc": "Fish in the Shattered Shoal."},
    "badge_aether_touched":  {"name": "Aether Touched",      "desc": "Fish in the Aether Depths."},
}
TITLES: dict[str, dict] = {
    "title_apprentice_angler": {"name": "Apprentice Angler",  "desc": "Reach level 10."},
    "title_veteran_fisher":    {"name": "Veteran Fisher",     "desc": "Reach level 30."},
    "title_master_angler":     {"name": "Master Angler",      "desc": "Reach level 50."},
    "title_shadow_fisher":     {"name": "Shadow Fisher",      "desc": "Fish in NQSC Reservoir 25 times."},
    "title_void_walker":       {"name": "Void Walker",        "desc": "Fish in Void Rift 10 times."},
    "title_the_first":         {"name": "The First",          "desc": "Be the first to reach Prestige 5."},
    "title_sea_captain":       {"name": "Sea Captain",        "desc": "Complete 10 expeditions."},
    "title_beast_slayer":      {"name": "Beast Slayer",       "desc": "Defeat 5 sea creature bosses."},
    "title_crew_captain":      {"name": "Crew Captain",       "desc": "Found a crew that reaches level 5."},
    "title_questmaster":       {"name": "Quest Master",       "desc": "Complete 50 daily quests."},
    "title_true_angler":       {"name": "True Angler",        "desc": "Discover every fish in the codex."},
    "title_depths_walker":     {"name": "Depths Walker",      "desc": "Reach level 60."},
    "title_voidtouched":       {"name": "Voidtouched",        "desc": "Reach level 75."},
    # ── Legacy / compensation titles ──────────────────────────────────────────
    "title_dream_drifter":  {
        "name": "Dream Drifter",
        "desc": "Lost in the currents of the Dream Realm. (Legacy)",
        "bonus": {"coin_pct": 0.05},
    },
    "title_abyssal_chosen": {
        "name": "Abyssal Chosen",
        "desc": "Called to the depths by something ancient. (Legacy)",
        "bonus": {"coin_pct": 0.05, "xp_pct": 0.03},
    },
}


# ---------------------------------------------------------------------------
# Expedition Routes
# ---------------------------------------------------------------------------

EXPEDITION_ROUTES: dict[str, dict] = {
    "route_coastal": {
        "name": "Coastal Patrol",
        "desc": "A calm sweep along the shoreline. Safe, steady returns.",
        "boat_required": 1,
        "durations": {
            "2h":  {"seconds": 7200,  "label": "2 hours",  "coins": (800,  1_600), "xp": (600,  1_200), "fish_count": (3, 6),  "zones": ["zone_novice_pond", "zone_river_delta"]},
            "6h":  {"seconds": 21600, "label": "6 hours",  "coins": (3_000, 6_000),"xp": (2_200, 4_500),"fish_count": (8, 14), "zones": ["zone_novice_pond", "zone_river_delta", "zone_shallow_reef"]},
            "12h": {"seconds": 43200, "label": "12 hours", "coins": (8_000,16_000),"xp": (6_000,12_000),"fish_count": (16,28), "zones": ["zone_river_delta", "zone_shallow_reef", "zone_nqsc_reservoir"]},
        },
        "flavour": [
            "The crew spotted dolphins following the hull.",
            "Fog rolled in at dawn, but the nets came up full.",
            "Calm seas and a good haul — a perfect patrol.",
            "Something bumped the hull in the shallows. Probably nothing.",
        ],
        "rare_item_chance": 0.05,
    },
    "route_open_sea": {
        "name": "Open Sea Run",
        "desc": "Push into deeper water. Riskier but far more rewarding.",
        "boat_required": 2,
        "durations": {
            "2h":  {"seconds": 7200,  "label": "2 hours",  "coins": (2_000,  4_000), "xp": (1_500,  3_000), "fish_count": (4, 8),   "zones": ["zone_coastal_cliffs", "zone_storm_bay"]},
            "6h":  {"seconds": 21600, "label": "6 hours",  "coins": (7_000, 13_000), "xp": (5_500, 10_000), "fish_count": (10, 18), "zones": ["zone_storm_bay", "zone_dreamscape_lake"]},
            "12h": {"seconds": 43200, "label": "12 hours", "coins": (15_000,28_000), "xp": (12_000,22_000), "fish_count": (20, 34), "zones": ["zone_storm_bay", "zone_dreamscape_lake", "zone_ancient_river"]},
        },
        "flavour": [
            "The crew wrestled a massive catch over the railing at midnight.",
            "Lightning struck the water three times. The fish practically jumped in.",
            "A thick mist rolled over the deck — and lifted with the nets full.",
            "Storm-force winds. The captain says it was 'character building'.",
        ],
        "rare_item_chance": 0.12,
    },
    "route_abyss": {
        "name": "Abyss Descent",
        "desc": "Send the Shadow Galleon into the deep dark. Only the bravest dare.",
        "boat_required": 3,
        "durations": {
            "2h":  {"seconds": 7200,  "label": "2 hours",  "coins": (8_000,  16_000), "xp": (6_000,  12_000), "fish_count": (4, 9),   "zones": ["zone_forgotten_shore", "zone_abyssal_trench"]},
            "6h":  {"seconds": 21600, "label": "6 hours",  "coins": (25_000, 50_000), "xp": (20_000, 40_000), "fish_count": (10, 20), "zones": ["zone_abyssal_trench", "zone_void_rift"]},
            "12h": {"seconds": 43200, "label": "12 hours", "coins": (55_000,110_000), "xp": (45_000, 85_000), "fish_count": (18, 35), "zones": ["zone_void_rift", "zone_nameless_deep"]},
        },
        "flavour": [
            "The instruments stopped working at 3,000 metres. The crew kept going.",
            "Something circled the galleon for six hours. Left when the nets dropped.",
            "Bioluminescent creatures guided the ship through absolute darkness.",
            "The stars looked wrong down here. The catch was extraordinary.",
        ],
        "rare_item_chance": 0.25,
    },
}

# Items that can drop as rare expedition bonuses (by route tier)
EXPEDITION_RARE_DROPS: dict[str, list] = {
    "route_coastal": ["bait_glowworm", "bait_grub", "buff_fishers_flask", "buff_golden_maggot"],
    "route_open_sea": ["bait_spirit_lure", "bait_dreamworm", "buff_lucky_charm_bait", "lure_lucky_charm", "lure_xp_orb"],
    "route_abyss":    ["bait_void_fragment", "bait_mythic_lure", "buff_lucky_charm_bait", "lure_lucky_charm", "lure_frenzy"],
}


# ---------------------------------------------------------------------------
# Sea Creature Bosses
# ---------------------------------------------------------------------------

BOSSES: dict[str, dict] = {
    "boss_saltjaw": {
        "name": "Saltjaw the Ancient",
        "desc": "A prehistoric shark scarred by a thousand battles. Its teeth are the size of swords.",
        "emoji": e("boss_saltjaw") or "🦈",
        "hp": 600,
        "zones": ["zone_shallow_reef", "zone_coastal_cliffs", "zone_storm_bay"],
        "spawn_chance": 0.04,
        "min_players": 1,
        "timeout": 600,
        "attacks": [
            {"name": "Crushing Bite",   "flavour": "Saltjaw lunges and tears the line!", "damage_to_player": 0},
            {"name": "Tailslap",        "flavour": "A colossal tailslap rocks your boat!", "damage_to_player": 0},
            {"name": "Death Roll",      "flavour": "It rolls and snaps — you barely hold on!", "damage_to_player": 0},
        ],
        "loot": {"coins": (1_500, 4_000),   "xp": (1_200, 2_500),   "bonus_items": ["bait_spirit_lure", "lure_lucky_charm"]},
        "color": 0x3498DB,
    },
    "boss_the_kraken": {
        "name": "The Kraken",
        "desc": "A many-armed nightmare that rises from the trench. Ink blackens the sea for miles.",
        "emoji": e("boss_kraken") or "🐙",
        "hp": 2000,
        "zones": ["zone_dreamscape_lake", "zone_ancient_river", "zone_forgotten_shore"],
        "spawn_chance": 0.025,
        "min_players": 2,
        "timeout": 900,
        "attacks": [
            {"name": "Tentacle Wrap",   "flavour": "A tentacle coils around the hull — it's trying to drag you down!", "damage_to_player": 0},
            {"name": "Ink Cloud",       "flavour": "Blinding ink fills the air! You fish by feel alone.", "damage_to_player": 0},
            {"name": "Crushing Depths", "flavour": "The Kraken pulls the bow underwater — hold on!", "damage_to_player": 0},
        ],
        "loot": {"coins": (12_000, 30_000), "xp": (10_000, 22_000), "bonus_items": ["bait_dreamworm", "lure_frenzy", "buff_lucky_charm_bait"]},
        "color": 0x9B59B6,
    },
    "boss_void_leviathan": {
        "name": "Void Leviathan",
        "desc": "A creature older than the sea itself. Reality bends around its body. Its eyes are dead stars.",
        "emoji": e("boss_leviathan") or "🌌",
        "hp": 6000,
        "zones": ["zone_abyssal_trench", "zone_void_rift", "zone_nameless_deep"],
        "spawn_chance": 0.015,
        "min_players": 3,
        "timeout": 1500,
        "attacks": [
            {"name": "Void Surge",      "flavour": "A wave of pure void energy tears across the water!", "damage_to_player": 0},
            {"name": "Reality Tear",    "flavour": "Space rips open around the beast — your rod phases through!", "damage_to_player": 0},
            {"name": "Star Devour",     "flavour": "It swallows the light. Total darkness. You hear only its breathing.", "damage_to_player": 0},
        ],
        "loot": {"coins": (60_000, 150_000), "xp": (50_000, 100_000), "bonus_items": ["bait_void_fragment", "bait_mythic_lure", "lure_lucky_charm"]},
        "color": 0xE74C3C,
    },
}

# Damage formula: rod_tier * 8 + hook_tier * 5 + prestige * 3 + random(5, 15)
BOSS_BASE_DAMAGE = {"rod": 8, "hook": 5, "prestige": 3, "random": (5, 15)}


# ---------------------------------------------------------------------------
# Fishing Crews
# ---------------------------------------------------------------------------

CREW_MAX_LEVEL = 20
CREW_MAX_MEMBERS = 10

def _build_crew_xp_table() -> list[int]:
    table = [0, 0]
    for lv in range(2, CREW_MAX_LEVEL + 2):
        table.append(table[-1] + int(500 * (lv ** 1.8)))
    return table

CREW_XP_TABLE = _build_crew_xp_table()

CREW_PERKS: dict[int, str] = {
    1:  "Crew tag displayed in profiles",
    3:  "+5% XP for all members while fishing",
    5:  "Access to Crew Shop",
    7:  "+5% coin drops for all members",
    10: "+10% XP and +10% coins for all members",
    13: "+5% rare fish chance for all members",
    15: "Crew expedition bonus: +15% rewards",
    18: "+15% rare fish chance for all members",
    20: "Maximum crew power — all bonuses stack",
}

# XP contributed to crew per catch
CREW_XP_PER_CATCH: dict[str, int] = {
    "common": 2, "uncommon": 6, "rare": 18, "epic": 55, "legendary": 160, "mythic": 500,
}

# Exclusive items only available in the Crew Shop (requires crew level 5)
CREW_SHOP: dict[str, dict] = {
    "rod_crew_tide":    {"name": "Tide Rod",         "tier": 6, "xp_mult": 1.90, "price": 25000, "max_dur": 130, "crew_level": 5,  "desc": "Forged by a master crew. Resonates with the ocean."},
    "rod_crew_abyss":   {"name": "Abyssal Crew Rod", "tier": 8, "xp_mult": 3.00, "price": 80000, "max_dur": 200, "crew_level": 15, "desc": "The pinnacle of cooperative craftsmanship. Stars inside."},
    "vest_crew":        {"name": "Crew Vest",          "tier": 4, "xp_mult": 1.45, "sell_mult": 1.30, "price": 15000, "crew_level": 5,  "desc": "Reinforced with crew insignia. You fish as one."},
    "bait_crew_chum":   {"name": "Crew Chum",          "price": 150, "crew_level": 5,
                         "tier_weights": {"rare": 0.10, "epic": 0.06, "legendary": 0.02},
                         "desc": "Mixed from the best baits by crew hands. Irresistible."},
    "buff_crew_spirit": {"name": "Crew Spirit",        "price": 500, "crew_level": 10, "duration": 3600,
                         "xp_bonus": 0.30, "sell_bonus": 0.15, "rare_bonus": 0.08, "protect_line": False,
                         "desc": "+30% XP, +15% coins, +8% rare chance for 1 hour."},
}

# Add crew gear to ALL_GEAR / ALL_CONSUMABLES so existing buy/equip/autocomplete logic works
# (Done at the bottom of this file after all dicts are defined)


# ---------------------------------------------------------------------------
# Daily Quest Pool
# ---------------------------------------------------------------------------

QUEST_POOL: list[dict] = [
    # catch-count quests
    {"id": "q_catch_5",        "min_level": 1,  "desc": "Catch **5** fish.",                         "type": "catch_count",      "target": 5,   "reward_coins": 80,    "reward_xp": 60},
    {"id": "q_catch_15",       "min_level": 5,  "desc": "Catch **15** fish.",                        "type": "catch_count",      "target": 15,  "reward_coins": 220,   "reward_xp": 180},
    {"id": "q_catch_30",       "min_level": 15, "desc": "Catch **30** fish.",                        "type": "catch_count",      "target": 30,  "reward_coins": 420,   "reward_xp": 350},
    # tier quests
    {"id": "q_uncommon_5",     "min_level": 1,  "desc": "Catch **5 uncommon** fish.",                "type": "tier_count",       "tier": "uncommon",   "target": 5,  "reward_coins": 150,   "reward_xp": 120},
    {"id": "q_rare_3",         "min_level": 10, "desc": "Catch **3 rare** fish.",                    "type": "tier_count",       "tier": "rare",       "target": 3,  "reward_coins": 300,   "reward_xp": 250},
    {"id": "q_rare_8",         "min_level": 20, "desc": "Catch **8 rare** fish.",                    "type": "tier_count",       "tier": "rare",       "target": 8,  "reward_coins": 700,   "reward_xp": 580},
    {"id": "q_epic_1",         "min_level": 20, "desc": "Catch **1 epic** fish.",                    "type": "tier_count",       "tier": "epic",       "target": 1,  "reward_coins": 500,   "reward_xp": 420},
    {"id": "q_epic_3",         "min_level": 30, "desc": "Catch **3 epic** fish.",                    "type": "tier_count",       "tier": "epic",       "target": 3,  "reward_coins": 3_000, "reward_xp": 2_500},
    {"id": "q_legendary_1",    "min_level": 35, "desc": "Catch **1 legendary** fish.",               "type": "tier_count",       "tier": "legendary",  "target": 1,  "reward_coins": 8_000, "reward_xp": 6_000},
    # zone quests
    {"id": "q_zone_novice",    "min_level": 1,  "desc": "Catch **10** fish in **Novice Pond**.",     "type": "zone_count",       "zone": "zone_novice_pond",     "target": 10, "reward_coins": 100,   "reward_xp": 80},
    {"id": "q_zone_storm",     "min_level": 25, "desc": "Catch **5** fish in **Storm Bay**.",        "type": "zone_count",       "zone": "zone_storm_bay",       "target": 5,  "reward_coins": 1_500, "reward_xp": 1_200},
    {"id": "q_zone_abyss",     "min_level": 45, "desc": "Catch **3** fish in **Abyssal Trench**.",   "type": "zone_count",       "zone": "zone_abyssal_trench",  "target": 3,  "reward_coins": 3_500, "reward_xp": 2_800},
    {"id": "q_zone_void",      "min_level": 50, "desc": "Catch **3** fish in **Void Rift**.",        "type": "zone_count",       "zone": "zone_void_rift",       "target": 3,  "reward_coins": 5_000, "reward_xp": 4_000},
    # weight quests
    {"id": "q_weight_50",      "min_level": 10, "desc": "Land a fish weighing **50 kg or more**.",   "type": "weight",           "target": 50,   "reward_coins": 250,   "reward_xp": 200},
    {"id": "q_weight_500",     "min_level": 25, "desc": "Land a fish weighing **500 kg or more**.",  "type": "weight",           "target": 500,  "reward_coins": 800,   "reward_xp": 650},
    {"id": "q_weight_5000",    "min_level": 40, "desc": "Land a fish weighing **5,000 kg or more**.", "type": "weight",          "target": 5000, "reward_coins": 12_000,"reward_xp": 9_000},
    # expedition quests
    {"id": "q_expedition",     "min_level": 15, "desc": "Complete **any expedition**.",              "type": "expedition",       "target": 1,  "reward_coins": 300,   "reward_xp": 250},
    {"id": "q_expedition_abyss","min_level": 40,"desc": "Complete an **Abyss Descent** expedition.", "type": "expedition_route", "route": "route_abyss", "target": 1, "reward_coins": 6_000, "reward_xp": 5_000},
    # boss quests
    {"id": "q_boss_assist",    "min_level": 25, "desc": "Deal damage to **any sea creature**.",      "type": "boss_damage",      "target": 1,  "reward_coins": 2_500, "reward_xp": 2_000},
    {"id": "q_boss_kill",      "min_level": 35, "desc": "Defeat **any sea creature**.",              "type": "boss_kill",        "target": 1,  "reward_coins": 8_000, "reward_xp": 6_500},
    # endgame quests
    {"id": "q_legendary_3",    "min_level": 55, "desc": "Catch **3 legendary** fish.",               "type": "tier_count",       "tier": "legendary",               "target": 3,  "reward_coins": 22_000, "reward_xp": 18_000},
    {"id": "q_mythic_1",       "min_level": 65, "desc": "Catch **1 mythic** fish.",                  "type": "tier_count",       "tier": "mythic",                  "target": 1,  "reward_coins": 35_000, "reward_xp": 28_000},
    {"id": "q_zone_shattered", "min_level": 60, "desc": "Catch **3** fish in **Shattered Shoal**.",  "type": "zone_count",       "zone": "zone_shattered_shoal",    "target": 3,  "reward_coins": 12_000, "reward_xp": 10_000},
    {"id": "q_zone_aether",    "min_level": 75, "desc": "Catch **3** fish in **Aether Depths**.",    "type": "zone_count",       "zone": "zone_aether_depths",      "target": 3,  "reward_coins": 25_000, "reward_xp": 20_000},
]

# Number of quests assigned per day
DAILY_QUEST_COUNT = 3

# ---------------------------------------------------------------------------
# Late-bind crew shop items into ALL_GEAR / ALL_CONSUMABLES / GEAR_SLOT
# (CREW_SHOP is defined after ALL_GEAR, so we patch here)
# ---------------------------------------------------------------------------

_CREW_GEAR_IDS  = {"rod_crew_tide", "rod_crew_abyss", "vest_crew"}
_CREW_CONS_IDS  = {"bait_crew_chum", "buff_crew_spirit"}

# These are populated after CREW_SHOP is defined — filled at import time
def _register_crew_shop() -> None:
    for iid, data in CREW_SHOP.items():
        if iid in _CREW_GEAR_IDS:
            ALL_GEAR[iid] = data
            if iid.startswith("rod_"):   GEAR_SLOT[iid] = "rod"
            elif iid.startswith("vest_"): GEAR_SLOT[iid] = "vest"
        elif iid in _CREW_CONS_IDS:
            ALL_CONSUMABLES[iid] = data

# Called once after ALL_CONSUMABLES is built (see below)

# ---------------------------------------------------------------------------
# Core roll & calculate helpers
# ---------------------------------------------------------------------------

_BASE_ESCAPE = {"common": 0.05, "uncommon": 0.08, "rare": 0.12,
                "epic": 0.18, "legendary": 0.25, "mythic": 0.35}


def roll_fish(zone_id: str, gear: dict, bait_id: str | None,
              lure_id: str | None, buff: dict | None, prestige: int,
              enchants: dict | None = None) -> tuple[str, str]:
    """Roll a random (fish_id, tier) for the current cast."""
    zone = ZONES[zone_id]
    weights: dict[str, float] = dict(zone["weights"])

    # Bait shifts tier weights
    if bait_id and bait_id in BAITS:
        tackle_bonus = TACKLE_BOXES.get(gear.get("tackle_box") or "", {}).get("bait_bonus", 0.0)
        for tier, bonus in BAITS[bait_id]["tier_weights"].items():
            weights[tier] = weights.get(tier, 0.0) + bonus * (1 + tackle_bonus)

    # Rare+ bonus from lure / buff / prestige / enchants
    rare_bonus = 0.0
    if lure_id and lure_id in LURES:
        rare_bonus += LURES[lure_id].get("rare_bonus", 0.0)
    if buff:
        rare_bonus += buff.get("rare_bonus", 0.0)
    rare_bonus += prestige * 0.01  # +1% per prestige
    if enchants:
        rare_bonus += sum(v["bonus_value"] for v in enchants.values()
                          if v["bonus_type"] == "rare_pct")

    if rare_bonus > 0:
        rare_tiers = ["rare", "epic", "legendary", "mythic"]
        shift = rare_bonus * sum(weights.get(t, 0) for t in rare_tiers)
        for t in rare_tiers:
            weights[t] = weights.get(t, 0.0) + shift / max(len(rare_tiers), 1)
        for t in ["common", "uncommon"]:
            weights[t] = max(0.0, weights.get(t, 0.0) - shift / 2)

    tiers = list(weights.keys())
    wvals = [max(0.0, weights[t]) for t in tiers]
    if sum(wvals) == 0:
        wvals = [1.0] * len(tiers)
    chosen_tier = random.choices(tiers, weights=wvals, k=1)[0]

    pool = zone["fish"].get(chosen_tier, [])
    if not pool:
        for t in ["common","uncommon","rare","epic","legendary","mythic"]:
            if zone["fish"].get(t):
                pool = zone["fish"][t]
                chosen_tier = t
                break
    return random.choice(pool), chosen_tier


def calculate_catch(fish_id: str, gear: dict, lure_id: str | None,
                    buff: dict | None, prestige: int,
                    enchants: dict | None = None) -> tuple[int, int, float, bool]:
    """Return (xp, coins, weight_kg, escaped)."""
    fish = FISH[fish_id]
    line  = LINES.get(gear.get("line") or "line_thin", LINES["line_thin"])
    hook  = HOOKS.get(gear.get("hook") or "hook_basic", HOOKS["hook_basic"])

    escape_chance = max(0.0, _BASE_ESCAPE.get(fish["tier"], 0.10)
                        - line["escape_reduction"] - hook["catch_bonus"])
    protect = buff.get("protect_line", False) if buff else False
    escaped = (not protect) and (random.random() < escape_chance)

    if escaped:
        return 0, 0, 0.0, True

    weight = round(random.uniform(*fish["weight"]), 2)

    ench = enchants or {}
    ench_xp   = sum(v["bonus_value"] for v in ench.values() if v["bonus_type"] == "xp_pct")
    ench_sell = sum(v["bonus_value"] for v in ench.values() if v["bonus_type"] == "sell_pct")

    rod_xp   = RODS.get(gear.get("rod") or "rod_driftwood", RODS["rod_driftwood"])["xp_mult"]
    vest_xp  = VESTS.get(gear.get("vest") or "", {}).get("xp_mult", 1.0)
    lure_xp  = LURES.get(lure_id, {}).get("xp_bonus", 0.0) if lure_id else 0.0
    buff_xp  = buff.get("xp_bonus", 0.0) if buff else 0.0
    prestige_mult = 1.0 + prestige * 0.05
    xp_mult = min(rod_xp * vest_xp * prestige_mult * (1 + lure_xp + buff_xp + ench_xp), XP_MULT_CAP)
    xp = int(random.randint(*fish["xp"]) * xp_mult)

    vest_sell = VESTS.get(gear.get("vest") or "", {}).get("sell_mult", 1.0)
    lure_sell = LURES.get(lure_id, {}).get("sell_bonus", 0.0) if lure_id else 0.0
    buff_sell = buff.get("sell_bonus", 0.0) if buff else 0.0
    coins = int(random.randint(*fish["sell"]) * vest_sell * (1 + lure_sell + buff_sell + ench_sell))

    return xp, coins, weight, False


# Register crew shop items now that all dicts are defined
_register_crew_shop()
