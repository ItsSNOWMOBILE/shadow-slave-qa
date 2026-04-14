# loader.py
import os
import sys
import time
import traceback

import console

BASE_PKG = "cogs"
SCAN_SUBDIRS = [""]   # os.walk from cogs/ root covers everything recursively

# Skip problematic cogs that need extra deps, etc.
BLOCKLIST = {
}

# ONLY load these cogs during migration (others are disabled/not yet migrated)
ALLOWLIST = {
    # Root cogs
    "cogs.converter",
    "cogs.webnovel",
    "cogs.help",
    "cogs.level",
    "cogs.makicoins",
    "cogs.slasherrors",
    "cogs.translator",
    "cogs.flow",

    # Moderation
    "cogs.moderation.automod",
    "cogs.moderation.invite_mod",
    "cogs.moderation.lockdown",
    "cogs.moderation.moderation_commands",
    "cogs.moderation.moderationlogs",
    "cogs.moderation.modlogs",
    "cogs.moderation.nsfw_check",
    "cogs.moderation.rolepersistence",
    "cogs.moderation.shafin_moderation",
    "cogs.moderation.threadmanagement",

    # Community
    "cogs.community.wager",
    "cogs.community.emojis",
    "cogs.community.fanart",
    "cogs.community.fanfic",
    "cogs.community.giveaway",
    "cogs.community.leaderboard",
    "cogs.community.mordret",
    "cogs.community.reputation",
    "cogs.community.starboard",
    "cogs.community.toni_eyes",
    "cogs.community.april_fools",
    "cogs.community.reddit_mirror.cog",

    # Entertainment
    "cogs.entertainment.blackjack",
    "cogs.entertainment.fun",
    "cogs.entertainment.rps",
    "cogs.entertainment.snake",
    "cogs.entertainment.tto",

    # Staff
    "cogs.staff.admin_cog",
    "cogs.staff.answered",
    "cogs.staff.claim",
    "cogs.staff.classroles",
    "cogs.staff.guildguides",
    "cogs.staff.report",
    "cogs.staff.tickets",

    # Game Core
    "cogs.game.core.progression",
    "cogs.game.core.inventory",
    "cogs.game.core.echoes",
    # "cogs.game.core.nightmare",  # file does not exist yet
    "cogs.game.combat.pve",
    "cogs.game.combat.pvp",

    # Fishing
    "cogs.game.fishing.fishing",

    # Game Extensions
    "cogs.game.economy.shop",
    "cogs.game.world.cycle",
    "cogs.game.world.dreamscape",
    "cogs.game.world.forgotten_shore",
    "cogs.game.world.forgotten_shore_explore",
    "cogs.game.world.nqsc",
    "cogs.game.data.seeder",

    # Infrastructure
    "cogs.infra.config_commands",
}

def _ensure_root_on_syspath():
    root = os.path.dirname(os.path.abspath(__file__))   # project root (where loader.py is)
    if root not in sys.path:
        sys.path.insert(0, root)

def _to_modname(cogs_root_dir: str, file_path: str) -> str:
    # rel path from cogs/ -> "game/world/forgotten_shore.py"
    rel = os.path.relpath(file_path, cogs_root_dir)
    mod = os.path.splitext(rel)[0].replace(os.sep, ".")  # "game.world.forgotten_shore"
    return f"{BASE_PKG}.{mod}" if mod else BASE_PKG

def _looks_like_extension(py_file: str) -> bool:
    # Cheap, no-import check to avoid loading helper modules
    try:
        with open(py_file, "r", encoding="utf-8") as f:
            return "def setup(" in f.read()
    except Exception:
        return False

async def load_extensions(bot):
    _ensure_root_on_syspath()
    project_root = os.path.dirname(os.path.abspath(__file__))
    cogs_root = os.path.join(project_root, BASE_PKG)
    if not os.path.isdir(cogs_root):
        console.error(f"Missing cogs directory: {cogs_root}")
        return []

    console.section("Extensions")

    loaded  = []
    failed  = []
    t0      = time.perf_counter()

    for sub in SCAN_SUBDIRS:
        scan_dir = os.path.join(cogs_root, sub) if sub else cogs_root
        if not os.path.isdir(scan_dir):
            continue

        for root, _, files in os.walk(scan_dir):
            for f in files:
                if not f.endswith(".py") or f == "__init__.py" or f.startswith("_"):
                    continue
                py_file = os.path.join(root, f)
                if not _looks_like_extension(py_file):
                    continue

                modname = _to_modname(cogs_root, py_file)

                if modname not in ALLOWLIST:
                    continue

                if modname in bot.extensions:
                    console.cog_skip(modname)
                    continue

                try:
                    await bot.load_extension(modname)
                    console.cog_ok(modname)
                    loaded.append(modname)
                except Exception as e:
                    console.cog_fail(modname, str(e))
                    failed.append(modname)
                    traceback.print_exc()

    if not loaded and not failed:
        console.info("No new extensions found.")

    console.loader_done(len(loaded), len(failed), time.perf_counter() - t0)
    return loaded
