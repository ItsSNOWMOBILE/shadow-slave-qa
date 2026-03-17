"""Unit tests for cogs/game/fishing/constants.py — pure logic, no Discord, no DB.

constants.py only imports json, random, pathlib so no stubs are needed.
If assets/emoji_ids.json exists locally, e() returns real strings;
otherwise it returns '' — both are valid in these tests.
"""

import os
import sys
import unittest
from unittest.mock import patch
import random as _random

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cogs.game.fishing.constants import (
    ACHIEVEMENTS, ALL_CONSUMABLES, ALL_GEAR, BAITS, BOATS, BUFFS, FISH,
    GEAR_SLOT, HOOKS, LINES, LURES, MAX_LEVEL, REELS, RODS, TACKLE_BOXES,
    TIER_COLOR, TIER_LABEL, TITLES, VESTS, XP_TABLE, ZONE_ORDER, ZONES,
    calculate_catch, e, level_from_xp, roll_fish, xp_progress,
)

VALID_TIERS = set(TIER_COLOR.keys())
REQUIRED_FISH_KEYS = {"name", "tier", "xp", "sell", "weight"}

_STARTER_GEAR = {
    "rod": "rod_driftwood", "reel": "reel_basic",
    "line": "line_thin",    "hook": "hook_basic",
    "tackle_box": None, "vest": None, "boat": None,
}
_BEST_GEAR = {
    "rod": "rod_anglers_legacy", "reel": "reel_void",
    "line": "line_unbreakable",  "hook": "hook_void",
    "tackle_box": "tackle_void", "vest": "vest_void", "boat": "boat_shadow_galleon",
}


# ---------------------------------------------------------------------------
# Fish data integrity
# ---------------------------------------------------------------------------

class TestFishData(unittest.TestCase):

    def test_total_fish_count(self):
        self.assertEqual(len(FISH), 60)

    def test_all_fish_have_required_keys(self):
        for fid, data in FISH.items():
            missing = REQUIRED_FISH_KEYS - data.keys()
            self.assertFalse(missing, f"{fid} missing: {missing}")

    def test_all_fish_tiers_valid(self):
        for fid, data in FISH.items():
            self.assertIn(data["tier"], VALID_TIERS, f"{fid} bad tier: {data['tier']}")

    def test_fish_xp_ranges_positive_and_ordered(self):
        for fid, data in FISH.items():
            lo, hi = data["xp"]
            self.assertGreater(lo, 0,  f"{fid}: xp low must be > 0")
            self.assertGreaterEqual(hi, lo, f"{fid}: xp range inverted")

    def test_fish_sell_ranges_positive_and_ordered(self):
        for fid, data in FISH.items():
            lo, hi = data["sell"]
            self.assertGreater(lo, 0,  f"{fid}: sell low must be > 0")
            self.assertGreaterEqual(hi, lo, f"{fid}: sell range inverted")

    def test_fish_weight_ranges_positive_and_ordered(self):
        for fid, data in FISH.items():
            lo, hi = data["weight"]
            self.assertGreater(lo, 0,  f"{fid}: weight low must be > 0")
            self.assertGreater(hi, lo, f"{fid}: weight range inverted (lo must be < hi)")

    def test_higher_tiers_have_higher_xp(self):
        tier_order = ["common", "uncommon", "rare", "epic", "legendary", "mythic"]
        avg_xp_by_tier = {}
        for t in tier_order:
            fish_in_tier = [d for d in FISH.values() if d["tier"] == t]
            if fish_in_tier:
                avg_xp_by_tier[t] = sum((d["xp"][0] + d["xp"][1]) / 2 for d in fish_in_tier) / len(fish_in_tier)
        tiers_present = [t for t in tier_order if t in avg_xp_by_tier]
        for i in range(len(tiers_present) - 1):
            t_lo, t_hi = tiers_present[i], tiers_present[i + 1]
            self.assertLess(avg_xp_by_tier[t_lo], avg_xp_by_tier[t_hi],
                            f"Avg XP: {t_lo} should be less than {t_hi}")


# ---------------------------------------------------------------------------
# Zone data integrity
# ---------------------------------------------------------------------------

class TestZoneData(unittest.TestCase):

    def test_zone_order_matches_zones_dict(self):
        self.assertEqual(list(ZONES.keys()), ZONE_ORDER)

    def test_all_zone_fish_exist_in_fish_dict(self):
        for zone_id, zone in ZONES.items():
            for tier, fish_list in zone["fish"].items():
                for fid in fish_list:
                    self.assertIn(fid, FISH, f"{zone_id}/{tier}: '{fid}' not in FISH")

    def test_zone_tier_weights_sum_to_one(self):
        for zone_id, zone in ZONES.items():
            total = sum(zone["weights"].values())
            self.assertAlmostEqual(total, 1.0, places=5,
                                   msg=f"{zone_id} weights sum to {total:.6f}")

    def test_zone_fish_tiers_match_weight_tiers(self):
        for zone_id, zone in ZONES.items():
            weight_tiers = set(zone["weights"].keys())
            fish_tiers   = set(zone["fish"].keys())
            self.assertEqual(weight_tiers, fish_tiers,
                             f"{zone_id}: weight tiers {weight_tiers} != fish tiers {fish_tiers}")

    def test_zone_pools_nonempty(self):
        for zone_id, zone in ZONES.items():
            for tier, fish_list in zone["fish"].items():
                self.assertTrue(fish_list, f"{zone_id}/{tier} fish pool is empty")

    def test_nameless_deep_requires_prestige(self):
        self.assertGreater(ZONES["zone_nameless_deep"].get("prestige_required", 0), 0)


# ---------------------------------------------------------------------------
# Gear data integrity
# ---------------------------------------------------------------------------

class TestGearData(unittest.TestCase):

    def test_gear_slot_covers_all_gear(self):
        for item_id in ALL_GEAR:
            self.assertIn(item_id, GEAR_SLOT, f"{item_id} missing from GEAR_SLOT")

    def test_starter_gear_is_free(self):
        for item_id in ("rod_driftwood", "reel_basic", "line_thin", "hook_basic"):
            self.assertEqual(ALL_GEAR[item_id]["price"], 0,
                             f"{item_id} should have price 0 (starter gear)")

    def test_rod_xp_multipliers_increase_with_tier(self):
        tiers = sorted(RODS.items(), key=lambda kv: kv[1]["tier"])
        mults = [d["xp_mult"] for _, d in tiers]
        for i in range(len(mults) - 1):
            self.assertLess(mults[i], mults[i + 1],
                            f"Rod xp_mult not monotonically increasing at index {i}")

    def test_reel_cooldowns_decrease_with_tier(self):
        tiers = sorted(REELS.items(), key=lambda kv: kv[1]["tier"])
        cds = [d["cooldown"] for _, d in tiers]
        for i in range(len(cds) - 1):
            self.assertGreater(cds[i], cds[i + 1],
                               f"Reel cooldown not decreasing at index {i}")

    def test_all_consumables_have_positive_price(self):
        for item_id, data in ALL_CONSUMABLES.items():
            self.assertIn("price", data, f"{item_id} missing 'price'")
            self.assertGreater(data["price"], 0, f"{item_id} price must be > 0")

    def test_achievements_and_titles_nonempty(self):
        self.assertTrue(ACHIEVEMENTS)
        self.assertTrue(TITLES)


# ---------------------------------------------------------------------------
# XP / level math
# ---------------------------------------------------------------------------

class TestLevelMath(unittest.TestCase):

    def test_level_1_at_zero_xp(self):
        self.assertEqual(level_from_xp(0), 1)

    def test_level_caps_at_max(self):
        self.assertEqual(level_from_xp(XP_TABLE[MAX_LEVEL] + 10_000_000), MAX_LEVEL)

    def test_level_at_exact_threshold(self):
        for lv in [2, 5, 10, 25, 50, 100]:
            self.assertEqual(level_from_xp(XP_TABLE[lv]), lv,
                             f"Expected level {lv} at XP_TABLE[{lv}]")

    def test_level_just_below_threshold(self):
        for lv in [2, 5, 10, 25, 50]:
            self.assertEqual(level_from_xp(XP_TABLE[lv] - 1), lv - 1,
                             f"1 XP below level {lv} threshold should be level {lv - 1}")

    def test_xp_table_monotonically_increasing(self):
        # Starts at index 2 because XP_TABLE[0] == XP_TABLE[1] == 0 by design
        for i in range(2, len(XP_TABLE) - 1):
            self.assertLess(XP_TABLE[i], XP_TABLE[i + 1],
                            f"XP_TABLE not increasing at index {i}")

    def test_xp_progress_at_start(self):
        lv, xp_in, xp_need = xp_progress(0)
        self.assertEqual(lv, 1)
        self.assertEqual(xp_in, 0)
        self.assertGreater(xp_need, 0)

    def test_xp_progress_at_max_level(self):
        lv, xp_in, xp_need = xp_progress(XP_TABLE[MAX_LEVEL])
        self.assertEqual(lv, MAX_LEVEL)
        self.assertEqual(xp_in, 0)
        self.assertEqual(xp_need, 0)  # sentinel for "prestige ready"

    def test_xp_progress_mid_level(self):
        # 50 XP into level 2
        lv, xp_in, xp_need = xp_progress(XP_TABLE[2] + 50)
        self.assertEqual(lv, 2)
        self.assertEqual(xp_in, 50)
        self.assertGreater(xp_need, 50)


# ---------------------------------------------------------------------------
# roll_fish
# ---------------------------------------------------------------------------

class TestRollFish(unittest.TestCase):

    def test_returns_valid_fish_and_tier(self):
        for _ in range(50):
            fish_id, tier = roll_fish("zone_novice_pond", _STARTER_GEAR, None, None, None, 0)
            self.assertIn(fish_id, FISH,       f"Unknown fish_id: {fish_id}")
            self.assertIn(tier, VALID_TIERS,   f"Unknown tier: {tier}")

    def test_result_belongs_to_zone_pool(self):
        zone_id   = "zone_novice_pond"
        zone_pool = {fid for fish_list in ZONES[zone_id]["fish"].values() for fid in fish_list}
        for _ in range(50):
            fish_id, _ = roll_fish(zone_id, _STARTER_GEAR, None, None, None, 0)
            self.assertIn(fish_id, zone_pool, f"{fish_id} not in {zone_id} pool")

    def test_void_rift_only_produces_high_tiers(self):
        allowed = {"legendary", "mythic"}
        for _ in range(50):
            _, tier = roll_fish("zone_void_rift", _STARTER_GEAR, None, None, None, 0)
            self.assertIn(tier, allowed, f"Unexpected tier {tier!r} in void rift")

    def test_nameless_deep_only_mythic(self):
        for _ in range(30):
            _, tier = roll_fish("zone_nameless_deep", _BEST_GEAR, None, None, None, 1)
            self.assertEqual(tier, "mythic")

    def test_all_zones_produce_valid_results(self):
        for zone_id in ZONES:
            fish_id, tier = roll_fish(zone_id, _BEST_GEAR, None, None, None, 0)
            self.assertIn(fish_id, FISH)
            self.assertIn(tier, VALID_TIERS)

    def test_bait_accepted_without_crash(self):
        fish_id, tier = roll_fish(
            "zone_novice_pond", _STARTER_GEAR, "bait_earthworm", None, None, 0
        )
        self.assertIn(fish_id, FISH)


# ---------------------------------------------------------------------------
# calculate_catch
# ---------------------------------------------------------------------------

class TestCalculateCatch(unittest.TestCase):

    def test_returns_four_tuple(self):
        result = calculate_catch("minnow", _STARTER_GEAR, None, None, 0)
        self.assertEqual(len(result), 4)

    def test_protection_scroll_prevents_all_escapes(self):
        buff = {"xp_bonus": 0.0, "sell_bonus": 0.0, "rare_bonus": 0.0, "protect_line": True}
        for _ in range(100):
            _, _, _, escaped = calculate_catch("the_nameless", _STARTER_GEAR, None, buff, 0)
            self.assertFalse(escaped, "Protection scroll should never allow an escape")

    def test_escaped_gives_zero_rewards(self):
        # Force escape: random.random() returns 0.0, always < any positive escape_chance.
        # No wraps — we don't need randint/uniform since calculate_catch returns early on escape.
        with patch("cogs.game.fishing.constants.random") as mock_r:
            mock_r.random.return_value = 0.0
            xp, coins, weight, escaped = calculate_catch("minnow", _STARTER_GEAR, None, None, 0)
        self.assertTrue(escaped)
        self.assertEqual(xp, 0)
        self.assertEqual(coins, 0)
        self.assertEqual(weight, 0.0)

    def test_normal_catch_gives_positive_rewards(self):
        # Force no escape: random.random() returns 1.0, never < escape_chance.
        # Use real randint/uniform for the actual reward rolls.
        with patch("cogs.game.fishing.constants.random") as mock_r:
            mock_r.random.return_value = 1.0
            mock_r.randint.side_effect = _random.randint
            mock_r.uniform.side_effect = _random.uniform
            xp, coins, weight, escaped = calculate_catch("minnow", _STARTER_GEAR, None, None, 0)
        self.assertFalse(escaped)
        self.assertGreater(xp, 0)
        self.assertGreater(coins, 0)
        self.assertGreater(weight, 0.0)

    def test_weight_within_fish_range(self):
        lo, hi = FISH["minnow"]["weight"]
        with patch("cogs.game.fishing.constants.random") as mock_r:
            mock_r.random.return_value = 1.0  # no escape
            mock_r.randint.side_effect = _random.randint
            mock_r.uniform.side_effect = _random.uniform
            _, _, weight, _ = calculate_catch("minnow", _STARTER_GEAR, None, None, 0)
        self.assertGreaterEqual(weight, lo)
        self.assertLessEqual(weight, hi)

    def test_best_rod_gives_more_xp_than_starter(self):
        # Fix randint to 10 so only the rod multiplier differs between the two calls.
        with patch("cogs.game.fishing.constants.random") as mock_r:
            mock_r.random.return_value = 1.0   # no escape
            mock_r.randint.return_value = 10   # fixed base roll
            mock_r.uniform.side_effect = _random.uniform
            xp_starter, _, _, _ = calculate_catch("perch", _STARTER_GEAR, None, None, 0)
            xp_best,    _, _, _ = calculate_catch("perch", _BEST_GEAR,    None, None, 0)
        self.assertGreater(xp_best, xp_starter,
                           f"Best gear XP ({xp_best}) should exceed starter ({xp_starter})")

    def test_prestige_increases_xp(self):
        with patch("cogs.game.fishing.constants.random") as mock_r:
            mock_r.random.return_value = 1.0
            mock_r.randint.return_value = 10
            mock_r.uniform.side_effect = _random.uniform
            xp0, _, _, _ = calculate_catch("perch", _STARTER_GEAR, None, None, prestige=0)
            xp5, _, _, _ = calculate_catch("perch", _STARTER_GEAR, None, None, prestige=5)
        self.assertGreater(xp5, xp0, "Prestige 5 should yield more XP than prestige 0")

    def test_unbreakable_line_reduces_escape_rate(self):
        # Escape probability with starter gear vs best gear over many trials
        # P(best > starter) should be overwhelmingly true for epic fish (18% base escape)
        n = 300
        starter_escapes = sum(calculate_catch("void_serpent", _STARTER_GEAR, None, None, 0)[3] for _ in range(n))
        best_escapes    = sum(calculate_catch("void_serpent", _BEST_GEAR,    None, None, 0)[3] for _ in range(n))
        self.assertGreater(starter_escapes, best_escapes,
                           "Better gear should yield fewer escapes over many trials")


# ---------------------------------------------------------------------------
# Emoji helper
# ---------------------------------------------------------------------------

class TestEmojiHelper(unittest.TestCase):

    def test_unknown_name_returns_empty_string(self):
        self.assertEqual(e("this_does_not_exist_xyz_abc"), "")

    def test_known_name_returns_valid_format_or_empty(self):
        result = e("minnow")
        # Either the emoji IDs file is present → <:minnow:ID>, or it's not → ''
        self.assertTrue(result == "" or (result.startswith("<:minnow:") and result.endswith(">")),
                        f"Unexpected emoji format: {result!r}")


if __name__ == "__main__":
    unittest.main()
