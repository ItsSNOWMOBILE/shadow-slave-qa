"""Async integration tests for cogs/game/fishing/db.py.

Uses a fresh temporary SQLite file per test (DB_PATH is patched) so these
tests are fully isolated and never touch production data.

Requires: aiosqlite (already a project dependency)
"""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Evict the aiosqlite mock installed by earlier test files (e.g. test_blackjack)
# and only the fishing.db module (NOT constants) so that:
#   1. re-importing db.py picks up the real aiosqlite, and
#   2. cogs.game.fishing.constants stays as the same module object that
#      test_fishing_constants.py already imported — keeping patch() targets aligned.
sys.modules.pop("aiosqlite", None)
sys.modules.pop("cogs.game.fishing.db", None)
sys.modules.pop("cogs.game.fishing", None)  # empty __init__, safe to re-import

import aiosqlite
import cogs.game.fishing.db as db


class TestFishingDB(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self._tmp = Path(path)
        self._patcher = patch.object(db, "DB_PATH", self._tmp)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        try:
            os.unlink(self._tmp)
        except FileNotFoundError:
            pass

    # ── Schema ───────────────────────────────────────────────────────────────

    async def test_init_db_creates_all_tables(self):
        await db.init_db()
        async with aiosqlite.connect(self._tmp) as conn:
            rows = await (await conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )).fetchall()
        table_names = {r[0] for r in rows}
        expected = {
            "fishing_profile", "fishing_equipment", "fishing_inventory",
            "fishing_codex",   "fishing_achievements", "fishing_buffs",
            "fishing_records",
        }
        self.assertEqual(expected, table_names & expected,
                         f"Missing tables: {expected - table_names}")

    async def test_init_db_idempotent(self):
        # Running init_db twice should not raise
        await db.init_db()
        await db.init_db()

    # ── Profile ──────────────────────────────────────────────────────────────

    async def test_get_profile_returns_none_for_unknown_user(self):
        await db.init_db()
        self.assertIsNone(await db.get_profile("unknown_user_000"))

    async def test_ensure_profile_creates_rows_with_defaults(self):
        await db.init_db()
        profile = await db.ensure_profile("user_001")
        self.assertEqual(profile["user_id"], "user_001")
        self.assertEqual(profile["total_xp"], 0)
        self.assertEqual(profile["total_catches"], 0)
        self.assertEqual(profile["zone_id"], "zone_novice_pond")
        self.assertEqual(profile["prestige"], 0)

    async def test_ensure_profile_is_idempotent(self):
        await db.init_db()
        await db.ensure_profile("user_002")
        # Manually set XP, then call ensure_profile again — must not reset it
        async with aiosqlite.connect(self._tmp) as conn:
            await conn.execute("UPDATE fishing_profile SET total_xp=999 WHERE user_id='user_002'")
            await conn.commit()
        profile = await db.ensure_profile("user_002")
        self.assertEqual(profile["total_xp"], 999)

    async def test_set_zone_updates_profile(self):
        await db.init_db()
        await db.ensure_profile("user_003")
        await db.set_zone("user_003", "zone_storm_bay")
        profile = await db.get_profile("user_003")
        self.assertEqual(profile["zone_id"], "zone_storm_bay")

    async def test_set_title_updates_profile(self):
        await db.init_db()
        await db.ensure_profile("user_004")
        await db.set_title("user_004", "title_master_angler")
        profile = await db.get_profile("user_004")
        self.assertEqual(profile["title"], "title_master_angler")

    async def test_set_title_can_be_cleared(self):
        await db.init_db()
        await db.ensure_profile("user_005")
        await db.set_title("user_005", "title_master_angler")
        await db.set_title("user_005", None)
        profile = await db.get_profile("user_005")
        self.assertIsNone(profile["title"])

    # ── Equipment ────────────────────────────────────────────────────────────

    async def test_get_equipment_returns_starter_defaults(self):
        await db.init_db()
        await db.ensure_profile("user_006")
        gear = await db.get_equipment("user_006")
        self.assertEqual(gear["rod"],  "rod_driftwood")
        self.assertEqual(gear["reel"], "reel_basic")
        self.assertEqual(gear["line"], "line_thin")
        self.assertEqual(gear["hook"], "hook_basic")

    async def test_set_equipment_slot(self):
        await db.init_db()
        await db.ensure_profile("user_007")
        await db.set_equipment_slot("user_007", "rod", "rod_void")
        gear = await db.get_equipment("user_007")
        self.assertEqual(gear["rod"], "rod_void")

    async def test_set_equipment_slot_to_none(self):
        await db.init_db()
        await db.ensure_profile("user_008")
        await db.set_equipment_slot("user_008", "lure", None)
        gear = await db.get_equipment("user_008")
        self.assertIsNone(gear["lure"])

    # ── Inventory ────────────────────────────────────────────────────────────

    async def test_get_item_count_returns_zero_for_unknown(self):
        await db.init_db()
        await db.ensure_profile("user_009")
        self.assertEqual(await db.get_item_count("user_009", "bait_earthworm"), 0)

    async def test_add_item_and_count(self):
        await db.init_db()
        await db.ensure_profile("user_010")
        await db.add_item("user_010", "bait_earthworm", 5)
        self.assertEqual(await db.get_item_count("user_010", "bait_earthworm"), 5)

    async def test_add_item_stacks(self):
        await db.init_db()
        await db.ensure_profile("user_011")
        await db.add_item("user_011", "bait_earthworm", 3)
        await db.add_item("user_011", "bait_earthworm", 7)
        self.assertEqual(await db.get_item_count("user_011", "bait_earthworm"), 10)

    async def test_remove_item_success(self):
        await db.init_db()
        await db.ensure_profile("user_012")
        await db.add_item("user_012", "bait_earthworm", 10)
        ok = await db.remove_item("user_012", "bait_earthworm", 4)
        self.assertTrue(ok)
        self.assertEqual(await db.get_item_count("user_012", "bait_earthworm"), 6)

    async def test_remove_item_insufficient_returns_false(self):
        await db.init_db()
        await db.ensure_profile("user_013")
        await db.add_item("user_013", "bait_earthworm", 2)
        ok = await db.remove_item("user_013", "bait_earthworm", 5)
        self.assertFalse(ok)
        self.assertEqual(await db.get_item_count("user_013", "bait_earthworm"), 2)

    async def test_remove_item_exact_quantity_depletes(self):
        await db.init_db()
        await db.ensure_profile("user_014")
        await db.add_item("user_014", "bait_earthworm", 3)
        ok = await db.remove_item("user_014", "bait_earthworm", 3)
        self.assertTrue(ok)
        self.assertEqual(await db.get_item_count("user_014", "bait_earthworm"), 0)

    async def test_get_inventory_returns_items_with_quantity(self):
        await db.init_db()
        await db.ensure_profile("user_015")
        await db.add_item("user_015", "bait_earthworm", 5)
        await db.add_item("user_015", "rod_iron", 1)
        inv = await db.get_inventory("user_015")
        item_ids = {row["item_id"] for row in inv}
        self.assertIn("bait_earthworm", item_ids)
        self.assertIn("rod_iron", item_ids)

    # ── Coins ────────────────────────────────────────────────────────────────

    async def test_spend_coins_success(self):
        await db.init_db()
        await db.ensure_profile("user_016")
        # Credit coins via a catch
        await db.update_after_catch("user_016", 0, 500, "minnow", 0.1, False, "zone_novice_pond")
        ok = await db.spend_coins("user_016", 200)
        self.assertTrue(ok)
        profile = await db.get_profile("user_016")
        self.assertEqual(profile["coins"], 300)

    async def test_spend_coins_insufficient_returns_false(self):
        await db.init_db()
        await db.ensure_profile("user_017")
        ok = await db.spend_coins("user_017", 1)  # 0 coins on fresh profile
        self.assertFalse(ok)

    async def test_spend_coins_exact_amount(self):
        await db.init_db()
        await db.ensure_profile("user_018")
        await db.update_after_catch("user_018", 0, 100, "minnow", 0.1, False, "zone_novice_pond")
        ok = await db.spend_coins("user_018", 100)
        self.assertTrue(ok)
        profile = await db.get_profile("user_018")
        self.assertEqual(profile["coins"], 0)

    # ── update_after_catch ────────────────────────────────────────────────────

    async def test_catch_increments_xp_and_coins(self):
        await db.init_db()
        await db.ensure_profile("user_019")
        profile = await db.update_after_catch("user_019", 50, 30, "minnow", 0.2, False, "zone_novice_pond")
        self.assertEqual(profile["total_xp"], 50)
        self.assertEqual(profile["coins"],    30)

    async def test_catch_increments_total_catches_and_streak(self):
        await db.init_db()
        await db.ensure_profile("user_020")
        await db.update_after_catch("user_020", 50, 30, "minnow", 0.2, False, "zone_novice_pond")
        await db.update_after_catch("user_020", 50, 30, "perch",  0.3, False, "zone_novice_pond")
        profile = await db.get_profile("user_020")
        self.assertEqual(profile["total_catches"], 2)
        self.assertEqual(profile["hot_streak"],    2)

    async def test_escape_resets_streak_but_not_catches(self):
        await db.init_db()
        await db.ensure_profile("user_021")
        await db.update_after_catch("user_021", 50, 30, "minnow", 0.2, False, "zone_novice_pond")
        await db.update_after_catch("user_021", 50, 30, "minnow", 0.2, False, "zone_novice_pond")
        await db.update_after_catch("user_021",  0,  0, "minnow", 0.0, True,  "zone_novice_pond")
        profile = await db.get_profile("user_021")
        self.assertEqual(profile["hot_streak"],    0,  "Streak should reset on escape")
        self.assertEqual(profile["total_catches"], 2,  "Escape should not count as a catch")

    async def test_escape_does_not_add_xp_or_coins(self):
        await db.init_db()
        await db.ensure_profile("user_022")
        await db.update_after_catch("user_022", 0, 0, "minnow", 0.0, True, "zone_novice_pond")
        profile = await db.get_profile("user_022")
        self.assertEqual(profile["total_xp"], 0)
        self.assertEqual(profile["coins"],    0)

    async def test_catch_updates_codex(self):
        await db.init_db()
        await db.ensure_profile("user_023")
        await db.update_after_catch("user_023", 50, 30, "minnow", 0.5, False, "zone_novice_pond")
        codex = await db.get_codex("user_023")
        self.assertIn("minnow", codex)
        self.assertEqual(codex["minnow"]["total_caught"], 1)

    async def test_codex_tracks_best_weight(self):
        await db.init_db()
        await db.ensure_profile("user_024")
        await db.update_after_catch("user_024", 50, 30, "minnow", 0.3, False, "zone_novice_pond")
        await db.update_after_catch("user_024", 50, 30, "minnow", 0.8, False, "zone_novice_pond")
        await db.update_after_catch("user_024", 50, 30, "minnow", 0.1, False, "zone_novice_pond")
        codex = await db.get_codex("user_024")
        self.assertAlmostEqual(codex["minnow"]["best_weight"], 0.8)
        self.assertEqual(codex["minnow"]["total_caught"], 3)

    async def test_escape_does_not_update_codex(self):
        await db.init_db()
        await db.ensure_profile("user_025")
        await db.update_after_catch("user_025", 0, 0, "minnow", 0.0, True, "zone_novice_pond")
        codex = await db.get_codex("user_025")
        self.assertNotIn("minnow", codex)

    async def test_nqsc_counter_increments_in_correct_zone(self):
        await db.init_db()
        await db.ensure_profile("user_026")
        await db.update_after_catch("user_026", 50, 30, "minnow", 0.2, False, "zone_nqsc_reservoir")
        profile = await db.get_profile("user_026")
        self.assertEqual(profile["nqsc_fishes"], 1)

    async def test_nqsc_counter_unchanged_in_other_zone(self):
        await db.init_db()
        await db.ensure_profile("user_027")
        await db.update_after_catch("user_027", 50, 30, "minnow", 0.2, False, "zone_novice_pond")
        profile = await db.get_profile("user_027")
        self.assertEqual(profile["nqsc_fishes"], 0)

    # ── Prestige ─────────────────────────────────────────────────────────────

    async def test_prestige_resets_xp_and_increments_prestige(self):
        await db.init_db()
        await db.ensure_profile("user_028")
        await db.update_after_catch("user_028", 9999, 0, "minnow", 0.1, False, "zone_novice_pond")
        await db.do_prestige("user_028")
        profile = await db.get_profile("user_028")
        self.assertEqual(profile["total_xp"], 0)
        self.assertEqual(profile["prestige"], 1)

    async def test_prestige_resets_gear_to_starter(self):
        await db.init_db()
        await db.ensure_profile("user_029")
        await db.set_equipment_slot("user_029", "rod",  "rod_void")
        await db.set_equipment_slot("user_029", "reel", "reel_void")
        await db.do_prestige("user_029")
        gear = await db.get_equipment("user_029")
        self.assertEqual(gear["rod"],  "rod_driftwood")
        self.assertEqual(gear["reel"], "reel_basic")

    # ── Records ──────────────────────────────────────────────────────────────

    async def test_new_record_returns_true(self):
        await db.init_db()
        is_new = await db.check_and_update_record("user_030", "minnow", 5.0)
        self.assertTrue(is_new)

    async def test_better_weight_beats_record(self):
        await db.init_db()
        await db.check_and_update_record("user_031", "minnow", 5.0)
        is_new = await db.check_and_update_record("user_031", "minnow", 7.0)
        self.assertTrue(is_new)

    async def test_worse_weight_does_not_beat_record(self):
        await db.init_db()
        await db.check_and_update_record("user_032", "minnow", 10.0)
        is_new = await db.check_and_update_record("user_032", "minnow", 5.0)
        self.assertFalse(is_new)

    async def test_equal_weight_does_not_beat_record(self):
        await db.init_db()
        await db.check_and_update_record("user_033", "minnow", 5.0)
        is_new = await db.check_and_update_record("user_033", "minnow", 5.0)
        self.assertFalse(is_new)

    async def test_get_records_returns_list(self):
        await db.init_db()
        await db.check_and_update_record("user_034", "minnow", 3.0)
        await db.check_and_update_record("user_034", "perch",  2.0)
        records = await db.get_records()
        fish_ids = {r["fish_id"] for r in records}
        self.assertIn("minnow", fish_ids)
        self.assertIn("perch",  fish_ids)

    # ── Achievements ─────────────────────────────────────────────────────────

    async def test_grant_and_retrieve_achievement(self):
        await db.init_db()
        await db.ensure_profile("user_035")
        await db.grant_achievement("user_035", "badge_first_cast")
        earned = await db.get_achievements("user_035")
        self.assertIn("badge_first_cast", earned)

    async def test_grant_achievement_idempotent(self):
        await db.init_db()
        await db.ensure_profile("user_036")
        await db.grant_achievement("user_036", "badge_first_cast")
        await db.grant_achievement("user_036", "badge_first_cast")  # second call — no error
        earned = await db.get_achievements("user_036")
        self.assertEqual(earned, {"badge_first_cast"})

    async def test_multiple_achievements(self):
        await db.init_db()
        await db.ensure_profile("user_037")
        for badge in ("badge_first_cast", "badge_century_catcher", "badge_prestige"):
            await db.grant_achievement("user_037", badge)
        earned = await db.get_achievements("user_037")
        self.assertEqual(len(earned), 3)

    # ── Buffs ────────────────────────────────────────────────────────────────

    async def test_apply_and_get_active_buff(self):
        await db.init_db()
        await db.ensure_profile("user_038")
        await db.apply_buff("user_038", "buff_fishers_flask", 3600)
        buff = await db.get_active_buff("user_038")
        self.assertIsNotNone(buff)
        self.assertEqual(buff["buff_id"], "buff_fishers_flask")

    async def test_expired_buff_returns_none(self):
        await db.init_db()
        await db.ensure_profile("user_039")
        await db.apply_buff("user_039", "buff_fishers_flask", -10)  # already expired
        buff = await db.get_active_buff("user_039")
        self.assertIsNone(buff)

    async def test_applying_new_buff_replaces_old(self):
        await db.init_db()
        await db.ensure_profile("user_040")
        await db.apply_buff("user_040", "buff_fishers_flask",    3600)
        await db.apply_buff("user_040", "buff_golden_maggot",    3600)
        buff = await db.get_active_buff("user_040")
        self.assertEqual(buff["buff_id"], "buff_golden_maggot")

    # ── Leaderboard ──────────────────────────────────────────────────────────

    async def test_leaderboard_sorted_by_xp(self):
        await db.init_db()
        await db.ensure_profile("user_ldr_a")
        await db.ensure_profile("user_ldr_b")
        await db.update_after_catch("user_ldr_a", 100, 50, "minnow", 0.1, False, "zone_novice_pond")
        await db.update_after_catch("user_ldr_b", 500, 200, "perch", 0.5, False, "zone_novice_pond")
        rows = await db.get_leaderboard("total_xp", limit=10)
        self.assertEqual(rows[0]["user_id"], "user_ldr_b")
        self.assertEqual(rows[1]["user_id"], "user_ldr_a")

    async def test_leaderboard_sorted_by_coins(self):
        await db.init_db()
        await db.ensure_profile("user_ldr_c")
        await db.ensure_profile("user_ldr_d")
        await db.update_after_catch("user_ldr_c", 0, 999, "minnow", 0.1, False, "zone_novice_pond")
        await db.update_after_catch("user_ldr_d", 0, 10,  "minnow", 0.1, False, "zone_novice_pond")
        rows = await db.get_leaderboard("coins", limit=10)
        user_ids = [r["user_id"] for r in rows]
        self.assertLess(user_ids.index("user_ldr_c"), user_ids.index("user_ldr_d"))

    async def test_leaderboard_respects_limit(self):
        await db.init_db()
        for i in range(5):
            uid = f"user_limit_{i}"
            await db.ensure_profile(uid)
            await db.update_after_catch(uid, i * 10, 0, "minnow", 0.1, False, "zone_novice_pond")
        rows = await db.get_leaderboard("total_xp", limit=3)
        self.assertLessEqual(len(rows), 3)


if __name__ == "__main__":
    unittest.main()
