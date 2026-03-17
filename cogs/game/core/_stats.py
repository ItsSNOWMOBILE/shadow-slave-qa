import json
from cogs.game.db.db import get_db
from cogs.game.data.balance import BASE_PLAYER_HP

# Aggregates player stats from Aspect + Equipped Memories
async def compute_player_stats(user_id: str) -> dict:
    hp = BASE_PLAYER_HP
    atk_min, atk_max = 10, 16
    armor = 0
    crit_pct = 0.0

    async with get_db() as db:
        # Aspect params
        row = await (await db.execute("SELECT params_json FROM aspects WHERE user_id=?", (user_id,))).fetchone()
        if row and row[0]:
            try:
                params = json.loads(row[0])
                attr = params.get("attribute", {})
                atk_min += int(attr.get("atk_min", 0))
                atk_max += int(attr.get("atk_max", 0))
                hp += int(attr.get("hp_bonus", 0))
                crit_pct += float(attr.get("crit_pct", 0.0))
            except Exception:
                pass

        # Equipped memories
        cur = await db.execute("""
          SELECT m.stats_json FROM inventory i JOIN memories m ON i.item_id=m.item_id
          WHERE i.user_id=? AND i.equipped_slot IS NOT NULL
        """, (user_id,))
        rows = await cur.fetchall()
        for (sj,) in rows:
            if not sj: continue
            stats = json.loads(sj)
            atk_min += int(stats.get("atk_min", 0))
            atk_max += int(stats.get("atk_max", 0))
            armor   += int(stats.get("armor", 0))
            hp      += int(stats.get("hp_bonus", 0))
            crit_pct += float(stats.get("crit_pct", 0.0))

    # basic clamp
    atk_min = max(1, atk_min)
    atk_max = max(atk_min + 1, atk_max)
    armor = max(0, armor)
    crit_pct = max(0.0, min(0.75, crit_pct))

    return {
        "hp": hp, "atk_min": atk_min, "atk_max": atk_max, "armor": armor, "crit_pct": crit_pct
    }
