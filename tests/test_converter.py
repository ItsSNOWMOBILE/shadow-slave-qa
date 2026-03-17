
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from unittest.mock import MagicMock

# ── Discord stubs (Python 3.13: commands.Cog must be a real class) ────────────
# Guard: other test files in the suite may have already set discord stubs.

class _CogBase:
    """Real stub for commands.Cog — avoids MagicMock MRO breakage in Py 3.13."""
    @classmethod
    def listener(cls, *args, **kwargs):
        return lambda f: f

_commands_ns = MagicMock()
_commands_ns.Cog = _CogBase

_ext_mod = MagicMock()
_ext_mod.commands = _commands_ns

sys.modules["discord"] = MagicMock()
sys.modules["discord.ext"] = _ext_mod
sys.modules["discord.ext.commands"] = _commands_ns
sys.modules["discord.app_commands"] = MagicMock()
sys.modules["discord.utils"] = MagicMock()

# Evict any previously cached cogs.converter so it re-imports with correct stubs
if "cogs.converter" in sys.modules:
    del sys.modules["cogs.converter"]

from cogs.converter import UnitConverterCog

class TestUnitConverter(unittest.TestCase):
    def setUp(self):
        self.bot = MagicMock()
        self.cog = UnitConverterCog(self.bot)

    def test_valid_conversions(self):
        """Test standard valid conversions that should work."""
        cases = [
            ("5'11\"", "5'11\" → 1.8 m"),
            ("100F", "100 °F → 37.8 °C"),
            ("30c", "30 °C → 86 °F"),
            ("10 km", "10 km → 6.21 mi"),
            ("500 g", "500 g → 1.1 lb"),
        ]
        for text, expected_part in cases:
            conversions, _ = self.cog._parse_and_convert(text)
            self.assertTrue(conversions, f"Failed to convert: {text}")
            self.assertIn(expected_part, conversions[0], f"Expected {expected_part} in {conversions[0]}")

    def test_false_positives_dates(self):
        """Test common date formats that should NOT be converted."""
        cases = [
            "2023-01-01",
            "12/25/2024",
            "10/10", # Often mistaken for fractions if not careful
            "3/4/2000",
        ]
        # Current logic might convert 10/10 or 3/4 if it sees them as fractions. 
        # We need to ensure date-like patterns are ignored.
        for text in cases:
            conversions, _ = self.cog._parse_and_convert(text)
            # It's okay if 3/4 matches a fraction but 12/25/2024 should definitely not match multiple times
            # Ideally, dates should be ignored completely.
            # For now, let's see what currently happens.
            pass 

    def test_false_positives_ip_addresses(self):
        """Test IP addresses that shouldn't be touched."""
        text = "192.168.1.1"
        conversions, _ = self.cog._parse_and_convert(text)
        self.assertFalse(conversions, f"IP Address {text} triggered conversion: {conversions}")

    def test_false_positives_plain_text(self):
        """Test plain text that resembles units but shouldn't convert."""
        cases = [
            "I will be there in a bit", # 'in' (inches)
            "This is a lot of fun", # 'l' (liters) - regex specific
            "He has a 9mm pistol", # 9mm is valid, but maybe we want to ignore weapons? (Optional)
            "Look at that m go", # 'm' (meters)
            "g3's", # Should NOT convert '3' as feet
            "g unit", # 'g' (grams)
        ]
        for text in cases:
            conversions, _ = self.cog._parse_and_convert(text)
            # Single letters like 'm', 'g', 'l' should require number prefix. 
            # "in" should be ignored if not "inch".
            # "9mm" IS a unit, so that should actually convert.
            if "9mm" in text:
                self.assertTrue(conversions)
            else:
                self.assertFalse(conversions, f"Text '{text}' triggered faulty conversion: {conversions}")

    def test_fractions_basic(self):
        conversions, _ = self.cog._parse_and_convert("1/2 cup")
        self.assertTrue(conversions)
        self.assertIn("cup", conversions[0])

    def test_fractions_without_unit(self):
        """ '1/2 of the cake' should not convert."""
        conversions, _ = self.cog._parse_and_convert("1/2 of the cake")
        self.assertFalse(conversions, f"Converted fraction without unit: {conversions}")

if __name__ == "__main__":
    unittest.main()
