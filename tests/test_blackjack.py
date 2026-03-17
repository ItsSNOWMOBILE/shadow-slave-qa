"""
Unit tests for pure logic functions in cogs/entertainment/blackjack.py

Functions under test (no Discord, no DB):
  - calculate_hand_value(hand) -> int
  - check_perfect_pair(hand)   -> Optional[str]
  - create_deck()              -> List[Tuple[str, str]]

Two real stub classes are provided:
  - _CogBase      → replaces commands.Cog  (used as base for Blackjack)
  - _LayoutViewStub → replaces discord.ui.LayoutView (used as base for
                      BlackjackLayout)
Everything else can be a MagicMock since it is never used as a base class.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── Discord stubs ─────────────────────────────────────────────────────────────

class _CogBase:
    """Real stub for commands.Cog including the @commands.Cog.listener() decorator."""
    @classmethod
    def listener(cls, *args, **kwargs):
        return lambda f: f

class _LayoutViewStub:
    """Real stub for discord.ui.LayoutView."""
    def __init__(self, *args, **kwargs): pass
    def add_item(self, item): pass
    def clear_items(self): pass

_commands_ns = MagicMock()
_commands_ns.Cog = _CogBase

_ext_mod = MagicMock()
_ext_mod.commands = _commands_ns

_ui_mod = MagicMock()
_ui_mod.LayoutView = _LayoutViewStub

sys.modules["discord"] = MagicMock()
sys.modules["discord.ext"] = _ext_mod
sys.modules["discord.ext.commands"] = _commands_ns
sys.modules["discord.app_commands"] = MagicMock()
sys.modules["discord.ui"] = _ui_mod
sys.modules["aiosqlite"] = MagicMock()
sys.modules["core"] = MagicMock()
sys.modules["core.config"] = MagicMock()

from cogs.entertainment.blackjack import (  # noqa: E402
    calculate_hand_value,
    check_perfect_pair,
    create_deck,
)


# ─────────────────────────────────────────────────────────────────────────────
# calculate_hand_value
# ─────────────────────────────────────────────────────────────────────────────

class TestCalculateHandValue(unittest.TestCase):

    def test_simple_numeric_hand(self):
        hand = [("hearts", "7"), ("spades", "9"), ("clubs", "3")]
        self.assertEqual(calculate_hand_value(hand), 19)

    def test_face_card_king_worth_ten(self):
        self.assertEqual(calculate_hand_value([("hearts", "K"), ("spades", "8")]), 18)

    def test_face_card_queen_worth_ten(self):
        self.assertEqual(calculate_hand_value([("hearts", "Q"), ("spades", "8")]), 18)

    def test_face_card_jack_worth_ten(self):
        self.assertEqual(calculate_hand_value([("hearts", "J"), ("spades", "8")]), 18)

    def test_natural_blackjack_ace_king(self):
        self.assertEqual(calculate_hand_value([("hearts", "A"), ("spades", "K")]), 21)

    def test_natural_blackjack_ace_queen(self):
        self.assertEqual(calculate_hand_value([("hearts", "A"), ("clubs", "Q")]), 21)

    def test_ace_stays_high_with_nine(self):
        # A(11) + 9 = 20 — no bust, ace stays at 11
        self.assertEqual(calculate_hand_value([("hearts", "A"), ("clubs", "9")]), 20)

    def test_soft_ace_reduces_to_avoid_bust(self):
        # A(11) + 6 + 8 = 25 → reduce ace → 15
        hand = [("hearts", "A"), ("clubs", "6"), ("diamonds", "8")]
        self.assertEqual(calculate_hand_value(hand), 15)

    def test_hard_bust(self):
        hand = [("hearts", "K"), ("spades", "Q"), ("clubs", "5")]
        self.assertEqual(calculate_hand_value(hand), 25)

    def test_two_aces(self):
        # A(11) + A(11) = 22 → reduce one ace → 12
        self.assertEqual(calculate_hand_value([("hearts", "A"), ("spades", "A")]), 12)

    def test_three_aces(self):
        # 33 → 23 → 13
        hand = [("hearts", "A"), ("spades", "A"), ("clubs", "A")]
        self.assertEqual(calculate_hand_value(hand), 13)

    def test_ace_with_five_and_five_stays_at_21(self):
        # A(11) + 5 + 5 = 21 — no reduction needed
        hand = [("hearts", "A"), ("clubs", "5"), ("diamonds", "5")]
        self.assertEqual(calculate_hand_value(hand), 21)

    def test_ten_plus_ace(self):
        self.assertEqual(calculate_hand_value([("hearts", "10"), ("spades", "A")]), 21)

    def test_single_card_numeric(self):
        self.assertEqual(calculate_hand_value([("hearts", "7")]), 7)

    def test_single_ace_is_eleven(self):
        self.assertEqual(calculate_hand_value([("hearts", "A")]), 11)


# ─────────────────────────────────────────────────────────────────────────────
# check_perfect_pair
# ─────────────────────────────────────────────────────────────────────────────

class TestCheckPerfectPair(unittest.TestCase):

    def test_different_ranks_returns_none(self):
        hand = [("hearts", "A"), ("hearts", "K")]
        self.assertIsNone(check_perfect_pair(hand))

    def test_fewer_than_two_cards_returns_none(self):
        self.assertIsNone(check_perfect_pair([("hearts", "A")]))

    def test_empty_hand_returns_none(self):
        self.assertIsNone(check_perfect_pair([]))

    def test_perfect_pair_same_suit_and_rank(self):
        self.assertEqual(check_perfect_pair([("hearts", "A"), ("hearts", "A")]), "perfect")

    def test_colored_pair_both_red(self):
        # Hearts + Diamonds are both red
        self.assertEqual(check_perfect_pair([("hearts", "A"), ("diamonds", "A")]), "colored")

    def test_colored_pair_both_black(self):
        # Clubs + Spades are both black
        self.assertEqual(check_perfect_pair([("clubs", "K"), ("spades", "K")]), "colored")

    def test_mixed_pair_red_and_black(self):
        self.assertEqual(check_perfect_pair([("hearts", "7"), ("spades", "7")]), "mixed")

    def test_mixed_pair_black_and_red(self):
        self.assertEqual(check_perfect_pair([("spades", "9"), ("diamonds", "9")]), "mixed")

    def test_three_cards_uses_only_first_two(self):
        hand = [("hearts", "A"), ("hearts", "A"), ("spades", "K")]
        self.assertEqual(check_perfect_pair(hand), "perfect")


# ─────────────────────────────────────────────────────────────────────────────
# create_deck
# ─────────────────────────────────────────────────────────────────────────────

class TestCreateDeck(unittest.TestCase):

    def setUp(self):
        self.deck = create_deck()

    def test_deck_has_52_cards(self):
        self.assertEqual(len(self.deck), 52)

    def test_no_duplicate_cards(self):
        self.assertEqual(len(self.deck), len(set(self.deck)))

    def test_deck_contains_all_four_suits(self):
        suits = {card[0] for card in self.deck}
        self.assertEqual(suits, {"hearts", "diamonds", "clubs", "spades"})

    def test_each_suit_has_13_cards(self):
        for suit in ("hearts", "diamonds", "clubs", "spades"):
            count = sum(1 for c in self.deck if c[0] == suit)
            self.assertEqual(count, 13, f"{suit} should have 13 cards")

    def test_deck_contains_all_ranks(self):
        expected = {"A", "K", "Q", "J", "10", "9", "8", "7", "6", "5", "4", "3", "2"}
        self.assertEqual({c[1] for c in self.deck}, expected)

    def test_successive_decks_differ_in_order(self):
        # P(two shuffles identical) = 1/52! ≈ 0
        self.assertNotEqual(self.deck, create_deck())


if __name__ == "__main__":
    unittest.main()
