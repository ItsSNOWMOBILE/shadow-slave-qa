"""
console.py — Styled terminal output for SpellWeave Bot.
No external dependencies. Uses ANSI escape codes only.
"""
from __future__ import annotations
import datetime
import re
import sys

# ── Windows: enable virtual terminal (ANSI) processing ───────────────────────
if sys.platform == "win32":
    try:
        import ctypes
        _k32 = ctypes.windll.kernel32
        _k32.SetConsoleMode(_k32.GetStdHandle(-11), 7)
    except Exception:
        pass

# ── ANSI codes ────────────────────────────────────────────────────────────────
R   = "\033[0m"
BD  = "\033[1m"
DM  = "\033[2m"

RED = "\033[91m"
GRN = "\033[92m"
YLW = "\033[93m"
BLU = "\033[94m"
PUR = "\033[95m"
CYN = "\033[96m"
WHT = "\033[97m"
GRY = "\033[90m"

# ── Helpers ───────────────────────────────────────────────────────────────────
_ANSI = re.compile(r"\033\[[0-9;]*m")

def _vlen(s: str) -> int:
    """Visible length of s (strips ANSI codes before measuring)."""
    return len(_ANSI.sub("", s))

def _rpad(s: str, w: int) -> str:
    return s + " " * max(0, w - _vlen(s))

def _center(s: str, w: int) -> str:
    n = max(0, w - _vlen(s))
    return " " * (n // 2) + s + " " * (n - n // 2)

def _ts() -> str:
    return f"{GRY}{datetime.datetime.now().strftime('%H:%M:%S')}{R}"

# ── Layout ────────────────────────────────────────────────────────────────────
_BW = 66    # inner width between ║ and ║ in the banner box
_LW = 80    # total line width for cog log lines

# ── Public API ────────────────────────────────────────────────────────────────

def banner() -> None:
    """Print the startup banner."""
    P = PUR + BD

    title   = f"{P}✦ ✦ ✦{R}  {BD + WHT}S P E L L W E A V E   B O T{R}  {P}✦ ✦ ✦{R}"
    sub     = f"{GRY}Dream Realm Edition   ·   discord.py{R}"
    divider = f"{DM + PUR}{'─' * _vlen(title)}{R}"

    def row(content: str = "") -> str:
        return f"  {P}║{R}{_center(content, _BW)}{P}║{R}"

    print()
    print(f"  {P}╔{'═' * _BW}╗{R}")
    print(row())
    print(row(title))
    print(row(divider))
    print(row(sub))
    print(row())
    print(f"  {P}╚{'═' * _BW}╝{R}")
    print()


def section(title: str) -> None:
    """Print a section divider line."""
    label = f"  {PUR + BD}◈{R}  {BD + WHT}{title}{R}  "
    tail_w = max(0, _LW - _vlen(label))
    print(f"\n{label}{GRY}{'─' * tail_w}{R}")


def cog_ok(modname: str) -> None:
    short = modname.removeprefix("cogs.")
    body  = f"  {GRY}│{R}  {GRN}✓{R}  {WHT}{short}{R}"
    print(f"{_rpad(body, _LW - 10)}  {_ts()}")


def cog_fail(modname: str, err: str) -> None:
    short = modname.removeprefix("cogs.")
    brief = (err[:42] + "…") if len(err) > 42 else err
    body  = f"  {GRY}│{R}  {RED}✗{R}  {RED + BD}{short}{R}  {GRY}{brief}{R}"
    print(f"{_rpad(body, _LW - 10)}  {_ts()}")


def cog_skip(modname: str) -> None:
    short = modname.removeprefix("cogs.")
    body  = f"  {GRY}│{R}  {GRY}⊘  {short}{R}"
    print(f"{_rpad(body, _LW - 10)}  {_ts()}")


def loader_done(loaded: int, failed: int, elapsed: float) -> None:
    ok   = f"{GRN + BD}{loaded}{R} loaded"
    fail = f"  {RED + BD}{failed}{R} failed" if failed else ""
    t    = f"{GRY}{elapsed:.2f}s{R}"
    body = f"  {GRY}└─{R}  {ok}{fail}  ·  {t}  "
    tail_w = max(0, _LW - _vlen(body))
    print(f"\n{body}{GRY}{'─' * tail_w}{R}\n")


def ready(name: str, uid: int, guilds: int, cogs: int) -> None:
    """Print the bot-online status box."""
    P = PUR + BD

    guild_s = f"{guilds} guild{'s' if guilds != 1 else ''}"
    cog_s   = f"{cogs} extension{'s' if cogs != 1 else ''}"

    r1 = f"{GRN + BD}●  ONLINE{R}   {BD + WHT}{name}{R}"
    r2 = f"{GRY}ID: {uid}   {guild_s}   {cog_s}{R}"

    inner_w = max(_vlen(r1), _vlen(r2))
    sep     = f"{GRY}{'─' * inner_w}{R}"

    def row(content: str) -> str:
        return f"  {P}║{R}  {_rpad(content, inner_w)}  {P}║{R}"

    bw = inner_w + 4
    print(f"\n  {P}╔{'═' * bw}╗{R}")
    print(row(r1))
    print(row(sep))
    print(row(r2))
    print(f"  {P}╚{'═' * bw}╝{R}\n")


def info(msg: str) -> None:
    print(f"  {CYN}◆{R}  {msg}  {_ts()}")


def warn(msg: str) -> None:
    print(f"  {YLW}⚠{R}  {YLW}{msg}{R}  {_ts()}")


def error(msg: str) -> None:
    print(f"  {RED}✗{R}  {RED}{msg}{R}  {_ts()}")
