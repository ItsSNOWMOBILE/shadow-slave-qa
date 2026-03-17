import re
from typing import List, Tuple, Optional, Dict
import discord
from discord.ext import commands
from discord.utils import utcnow
from datetime import datetime

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

COOLDOWN_SECONDS = 180  # 3 minutes per user
DELETE_DELAY = 120.0    # Seconds before the bot deletes its own conversion reply

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class UnitConverterCog(commands.Cog):
    """
    Listens for messages with units and replies with conversions.
    - SI -> US: "In freedom units, that would be: ..."
    - US -> SI: "For the rest of the planet, that's: ..."
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.user_last_conversion: Dict[int, datetime] = {}

        # ---------- Unit definitions ----------
        # NOTE: 'in' is deliberately excluded from aliases to avoid matching the preposition "in".
        
        self.categories = {
            "temperature": {
                "units": {
                    "c": {"aliases": ["c", "°c", "celsius", "centigrade"], "system": "si"},
                    "f": {"aliases": ["f", "°f", "fahrenheit"], "system": "us"},
                }
            },
            "length": {
                "base": "m",
                "units": {
                    # US
                    "in": {"aliases": ['inch', 'inches', '"'], "to_base": 0.0254, "system": "us"},
                    "ft": {"aliases": ['ft', 'foot', 'feet', "'"], "to_base": 0.3048, "system": "us"},
                    "yd": {"aliases": ['yd', 'yard', 'yards'], "to_base": 0.9144, "system": "us"},
                    "mi": {"aliases": ['mi', 'mile', 'miles'], "to_base": 1609.344, "system": "us"},
                    # SI
                    "mm": {"aliases": ['mm', 'millimeter', 'millimetres'], "to_base": 0.001, "system": "si"},
                    "cm": {"aliases": ['cm', 'centimeter', 'centimetres'], "to_base": 0.01, "system": "si"},
                    "m":  {"aliases": ['m', 'meter', 'metres'], "to_base": 1.0, "system": "si"},
                    "km": {"aliases": ['km', 'kilometer', 'kilometres'], "to_base": 1000.0, "system": "si"},
                },
            },
            "mass": {
                "base": "g",
                "units": {
                    # US
                    "oz": {"aliases": ['oz', 'ounce', 'ounces'], "to_base": 28.349523125, "system": "us"},
                    "lb": {"aliases": ['lb', 'lbs', 'pound', 'pounds'], "to_base": 453.59237, "system": "us"},
                    "st": {"aliases": ['stone', 'stones', 'st'], "to_base": 6350.29318, "system": "us"}, # UK/Hybrid
                    "short_ton": {"aliases": ['ton', 'tons', 'short ton'], "to_base": 907184.74, "system": "us"},
                    # SI
                    "mg": {"aliases": ['mg', 'milligram', 'milligrams'], "to_base": 0.001, "system": "si"},
                    "g":  {"aliases": ['g', 'gram', 'grams'], "to_base": 1.0, "system": "si"},
                    "kg": {"aliases": ['kg', 'kilogram', 'kilograms'], "to_base": 1000.0, "system": "si"},
                    "t":  {"aliases": ['t', 'tonne', 'tonnes', 'metric ton'], "to_base": 1_000_000.0, "system": "si"},
                },
            },
            "volume": {
                "base": "mL",
                "units": {
                    # US
                    "floz": {"aliases": ['fl oz', 'floz', 'fluid ounce'], "to_base": 29.5735295625, "system": "us"},
                    "cup":  {"aliases": ['cup', 'cups'], "to_base": 236.5882365, "system": "us"},
                    "pt":   {"aliases": ['pt', 'pint', 'pints'], "to_base": 473.176473, "system": "us"},
                    "qt":   {"aliases": ['qt', 'quart', 'quarts'], "to_base": 946.352946, "system": "us"},
                    "gal":  {"aliases": ['gal', 'gallon', 'gallons'], "to_base": 3785.411784, "system": "us"},
                    # SI
                    "ml":   {"aliases": ['ml', 'milliliter', 'millilitres'], "to_base": 1.0, "system": "si"},
                    "l":    {"aliases": ['l', 'L', 'liter', 'litres'], "to_base": 1000.0, "system": "si"},
                },
            },
            "speed": {
                "base": "m_per_s",
                "units": {
                    "mph": {"aliases": ['mph'], "to_base": 0.44704, "system": "us"},
                    "kph": {"aliases": ['kph', 'km/h', 'kmh'], "to_base": 0.2777777778, "system": "si"},
                    "mps": {"aliases": ['m/s', 'mps'], "to_base": 1.0, "system": "si"},
                },
            },
        }

        # ---------- Normalization & Regex ----------
        self.primes = {"’": "'", "′": "'", "“": '"', "”": '"', "″": '"'}
        self.url_or_code = re.compile(r"```.*?```|`.*?`|https?://\S+", flags=re.DOTALL | re.IGNORECASE)

        # Ignore storage/bandwidth/tech tokens
        self.ignore_tokens = re.compile(
            r"""(?xi)
            (?:
                \b\d{1,3}(?:,\d{3})*(?:\.\d+)?|\b\d+(?:\.\d+)? 
            )
            \s*
            (?:
                ki?b|mi?b|gi?b|ti?b|pi?b|
                kb|mb|gb|tb|pb|
                k?bps|mbps|gbps|tbps|
                hz|khz|mhz|ghz|
                fps|dpi|ppi
            )\b
            | \d{1,3}(?:\.\d{1,3}){3}     # IP address
            | \d{4}-\d{2}-\d{2}           # Dates YYYY-MM-DD
            | \d{1,2}/\d{1,2}/\d{2,4}     # Dates MM/DD/YYYY
            """
        )

        # Build Alias Map
        alias_map = {}
        for cat, data in self.categories.items():
            if cat == "temperature": continue
            for key, meta in data["units"].items():
                for a in meta["aliases"]:
                    alias_map[a] = (cat, key)

        self._alias_to_key = {a.lower(): v for a, v in alias_map.items()}
        sorted_aliases = sorted(alias_map.keys(), key=len, reverse=True)

        def _wrap_alias(a: str) -> str:
            if not any(ch.isalpha() for ch in a): return re.escape(a)
            body = re.escape(a)
            # Case-sensitivity for single letter SI
            if a in {"m", "g", "l"}: body = fr"(?-i:{body})"
            return rf"(?<![A-Za-z]){body}(?![A-Za-z])"

        unit_alternation = "|".join(_wrap_alias(a) for a in sorted_aliases)

        NUMBER = r"""
            -?                          # optional sign
            (?:
                \d{1,3}(?:,\d{3})*(?:\.\d+)? 
              | \d+(?:\.\d+)? 
              | \d+\s+\d+/\d+           # mixed fraction
              | \d+/\d+                 # fraction
            )
        """

        self.unit_pattern = re.compile(
            rf"(?<!\w)(?P<value>{NUMBER})\s*(?P<unit>{unit_alternation})",
            flags=re.IGNORECASE | re.VERBOSE,
        )

        self.temp_pattern = re.compile(
            rf"""
            (?P<value>{NUMBER})
            \s*
            (?:°\s*|deg(?:ree|rees)?\s*)?
            (?P<unit>[CFcf])
            (?=\b|[\s\.\!\?,;:])
            """,
            flags=re.IGNORECASE | re.VERBOSE,
        )

        # Special Forms
        self.feet_inches_pattern = re.compile(r"\b(?P<feet>\d+)\s*'\s*(?P<inches>\d+)(?:\s*\"|\b)")
        self.fraction_inches = re.compile(r"\b(?P<num>\d+)\s*/\s*(?P<den>\d+)\s*\"")
        self.dimensions_in = re.compile(
            r"""\b(?P<a>\d+(?:\.\d+)?|\d+\s+\d+/\d+|\d+/\d+)\s*(?:x|×)\s*
                (?P<b>\d+(?:\.\d+)?|\d+\s+\d+/\d+|\d+/\d+)\s*(?:inch|inches|\")\b
            """, re.IGNORECASE | re.VERBOSE
        )

    # ────────────────────────────────────────────────────────────────────────────────
    # Formatting & Math
    # ────────────────────────────────────────────────────────────────────────────────

    def _format_number(self, x: float) -> str:
        if abs(x) < 1: s = f"{x:.3f}"
        elif abs(x) < 10: s = f"{x:.2f}"
        else: s = f"{x:.1f}"
        return s.rstrip('0').rstrip('.') if '.' in s else s

    # Unit Selection Logic
    def _choose_si_length(self, m: float) -> Tuple[float, str]:
        if abs(m) < 0.01: return m * 1000, "mm"
        if abs(m) < 1: return m * 100, "cm"
        if abs(m) >= 1000: return m / 1000, "km"
        return m, "m"

    def _choose_us_length(self, m: float) -> Tuple[float, str]:
        inches = m / 0.0254
        if abs(inches) < 12: return inches, "in"
        feet = inches / 12
        if abs(feet) < 1000: return feet, "ft"
        return feet / 5280, "mi"

    def _choose_si_mass(self, g: float) -> Tuple[float, str]:
        if abs(g) < 1: return g * 1000, "mg"
        if abs(g) >= 1000: return g / 1000, "kg"
        return g, "g"

    def _choose_us_mass(self, g: float) -> Tuple[float, str]:
        lbs = g / 453.59237
        if abs(lbs) < 0.1: return g / 28.349523125, "oz"
        if abs(lbs) >= 2000: return g / 907184.74, "ton"
        return lbs, "lb"

    def _choose_si_volume(self, mL: float) -> Tuple[float, str]:
        return (mL / 1000, "L") if abs(mL) >= 1000 else (mL, "mL")

    def _choose_us_volume(self, mL: float) -> Tuple[float, str]:
        gal = mL / 3785.411784
        if abs(gal) >= 1: return gal, "gal"
        qt = mL / 946.352946
        if abs(qt) >= 1: return qt, "qt"
        cups = mL / 236.5882365
        if abs(cups) >= 1: return cups, "cup"
        return mL / 29.5735295625, "fl oz"

    def _choose_si_speed(self, mps: float) -> Tuple[float, str]:
        return mps * 3.6, "km/h"

    def _choose_us_speed(self, mps: float) -> Tuple[float, str]:
        return mps / 0.44704, "mph"

    def _parse_numeric_token(self, s: str) -> float:
        s = s.strip()
        if " " in s and "/" in s:
            whole, frac = s.split(None, 1)
            num, den = frac.split("/", 1)
            return float(whole.replace(",", "")) + float(num) / float(den)
        if "/" in s:
            num, den = s.split("/", 1)
            return float(num) / float(den)
        return float(s.replace(",", ""))

    # ────────────────────────────────────────────────────────────────────────────────
    # Core Conversion Logic
    # ────────────────────────────────────────────────────────────────────────────────

    def _convert_temp(self, value: float, unit: str) -> Tuple[str, str]:
        u = unit.lower().replace("°", "").strip()
        if u == "f":
            c = (value - 32) * 5.0 / 9.0
            return f"{self._format_number(c)} °C", "to_si"
        else:
            f = (value * 9.0 / 5.0) + 32
            return f"{self._format_number(f)} °F", "to_us"

    def _convert_any(self, value: float, cat: str, key: str) -> Tuple[str, str]:
        meta = self.categories[cat]["units"][key]
        system = meta["system"]
        base_val = value * meta["to_base"]

        if cat == "length":
            if system == "us":
                v, u = self._choose_si_length(base_val)
                return f"{self._format_number(v)} {u}", "to_si"
            else:
                v, u = self._choose_us_length(base_val)
                return f"{self._format_number(v)} {u}", "to_us"
        
        elif cat == "mass":
            if system == "us":
                v, u = self._choose_si_mass(base_val)
                return f"{self._format_number(v)} {u}", "to_si"
            else:
                v, u = self._choose_us_mass(base_val)
                return f"{self._format_number(v)} {u}", "to_us"

        elif cat == "volume":
            if system == "us":
                v, u = self._choose_si_volume(base_val)
                return f"{self._format_number(v)} {u}", "to_si"
            else:
                v, u = self._choose_us_volume(base_val)
                return f"{self._format_number(v)} {u}", "to_us"

        elif cat == "speed":
            if system == "us":
                v, u = self._choose_si_speed(base_val)
                return f"{self._format_number(v)} {u}", "to_si"
            else:
                v, u = self._choose_us_speed(base_val)
                return f"{self._format_number(v)} {u}", "to_us"

        raise ValueError("Unsupported category")

    # ────────────────────────────────────────────────────────────────────────────────
    # Parsing & Scansion
    # ────────────────────────────────────────────────────────────────────────────────

    def _scrub_text(self, text: str) -> str:
        s = self.url_or_code.sub("", text)
        for src, dst in self.primes.items():
            s = s.replace(src, dst)
        s = self.ignore_tokens.sub("", s)
        return s

    def _parse_and_convert(self, text: str) -> Tuple[List[str], Optional[str]]:
        conversions = []
        direction = None
        consumed = [] # List of (start, end) tuples

        def _mark(span): consumed.append(span)
        def _overlaps(span):
            a0, a1 = span
            for b0, b1 in consumed:
                if not (a1 <= b0 or a0 >= b1): return True
            return False

        scrubbed = self._scrub_text(text)

        # 1. Complex Form: Feet & Inches (5'11")
        for m in self.feet_inches_pattern.finditer(scrubbed):
            _mark(m.span())
            feet = float(m.group("feet"))
            inches = float(m.group("inches"))
            meters = (feet * 12 + inches) * 0.0254
            v, u = self._choose_si_length(meters)
            conversions.append(f"{self._format_number(feet)}'{self._format_number(inches)}\" → {self._format_number(v)} {u}")
            direction = direction or "to_si"

        # 2. Complex Form: Fractional Inches (1/2")
        for m in self.fraction_inches.finditer(scrubbed):
            if _overlaps(m.span()): continue
            _mark(m.span())
            num = float(m.group("num"))
            den = float(m.group("den"))
            meters = (num / den) * 0.0254
            v, u = self._choose_si_length(meters)
            conversions.append(f'{int(num)}/{int(den)}" → {self._format_number(v)} {u}')
            direction = direction or "to_si"

        # 3. Complex Form: Dimensions (3x5 inches)
        for m in self.dimensions_in.finditer(scrubbed):
            if _overlaps(m.span()): continue
            _mark(m.span())
            a = self._parse_numeric_token(m.group("a"))
            b = self._parse_numeric_token(m.group("b"))
            for label, val in (("width", a), ("height", b)):
                meters = val * 0.0254
                v, u = self._choose_si_length(meters)
                conversions.append(f'{label}: {self._format_number(val)}" → {self._format_number(v)} {u}')
                direction = direction or "to_si"

        # 4. Temperatures
        for m in self.temp_pattern.finditer(scrubbed):
            if _overlaps(m.span()): continue
            _mark(m.span())
            val = self._parse_numeric_token(m.group("value"))
            unit = m.group("unit")
            conv, d = self._convert_temp(val, unit)
            in_unit = "°F" if unit.lower() == "f" else "°C"
            conversions.append(f"{self._format_number(val)} {in_unit} → {conv}")
            direction = direction or d

        # 5. General Units
        for m in self.unit_pattern.finditer(scrubbed):
            if _overlaps(m.span()): continue
            raw_val = m.group("value")
            raw_unit = m.group("unit")

            # Heuristics to skip false positives
            if raw_unit in {'"', "'"} and (self.feet_inches_pattern.search(scrubbed) or m.start('unit') > m.end('value')):
                continue

            # Skip ordinals masquerading as Stone (1st, 2nd, etc.)
            if raw_unit.lower() == 'st' and m.start('unit') == m.end('value'):
                if raw_val.endswith('1') and not raw_val.endswith('11'): continue
                if raw_val.endswith('2') and not raw_val.endswith('12'): continue
                if raw_val.endswith('3') and not raw_val.endswith('13'): continue

            key_tuple = self._alias_to_key.get(raw_unit.lower())
            if not key_tuple: continue

            val = self._parse_numeric_token(raw_val)
            conv, d = self._convert_any(val, *key_tuple)
            conversions.append(f"{self._format_number(val)} {raw_unit} → {conv}")
            direction = direction or d

        return conversions, direction

    # ────────────────────────────────────────────────────────────────────────────────
    # Discord Event Listener
    # ────────────────────────────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        # Ignore messages that are likely replies from this bot itself to avoid loops
        if message.content.startswith(("In freedom units,", "For the rest of the planet,")):
            return

        conversions, direction = self._parse_and_convert(message.content)
        if not conversions:
            return

        # Check Cooldown
        now = utcnow()
        last = self.user_last_conversion.get(message.author.id)
        if last:
            elapsed = (now - last).total_seconds()
            if elapsed < COOLDOWN_SECONDS:
                remaining = int(COOLDOWN_SECONDS - elapsed)
                mins, secs = divmod(remaining, 60)
                try:
                    await message.reply(
                        f"⏳ Easy there, unit wizard — try again in {mins}m {secs}s.",
                        delete_after=5.0,
                        allowed_mentions=discord.AllowedMentions.none()
                    )
                except discord.HTTPException:
                    pass
                return

        self.user_last_conversion[message.author.id] = now

        # Construct Reply
        body = "\n".join(conversions)
        # Prevent huge messages
        if len(body) > 1900:
            body = body[:1900] + "\n... (truncated)"

        prefix = "In freedom units, that would be:" if direction == "to_us" else "For the rest of the planet, that's:"
        reply = f"{prefix}\n{body}"

        try:
            await message.reply(
                reply, 
                delete_after=DELETE_DELAY,
                allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.HTTPException:
            await message.channel.send(reply, delete_after=DELETE_DELAY)

async def setup(bot: commands.Bot):
    await bot.add_cog(UnitConverterCog(bot))