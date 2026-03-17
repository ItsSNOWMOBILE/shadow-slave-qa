# cogs/game/ui/status_card.py
# Spell-style profile card renderer (Pillow) with auto layout.

from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

# ---------- Theming ----------
THEME = {
    "Sleeper":   {"accent": (116, 195, 255), "chip": (30, 62, 90)},
    "Awakened":  {"accent": (88, 196, 255),  "chip": (18, 118, 168)},
    "Fallen":    {"accent": (78, 180, 255),  "chip": (16, 110, 168)},
    "Ascendant": {"accent": (145, 232, 255), "chip": (20, 124, 178)},
    "default":   {"accent": (88, 196, 255),  "chip": (18, 118, 168)},
}

BG_TOP = (12, 16, 22)
BG_BOT = (10, 12, 16)
PANEL = (24, 30, 40)
PANEL_INNER = (18, 24, 32)
TEXT = (220, 235, 255)
TEXT_SOFT = (162, 182, 210)
TEXT_DIM = (130, 150, 170)
WHITE = (255, 255, 255)

# ---------- Fonts ----------
def _load_font(size, weight="regular"):
    try:
        if weight == "bold":
            return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
        if weight == "mono":
            return ImageFont.truetype("DejaVuSansMono.ttf", size)
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except Exception:
        return ImageFont.load_default()

FONT_H1 = _load_font(54, "bold")
FONT_NAME = _load_font(44, "bold")
FONT_H2 = _load_font(32, "bold")
FONT_BODY = _load_font(28)
FONT_SMALL = _load_font(22)
FONT_MONO = _load_font(26, "mono")

# ---------- Helpers ----------
def _rounded_rect(draw: ImageDraw.ImageDraw, xy, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)

def _pill(draw, x, y, text, font, pad_x=18, pad_y=10, fg=TEXT, bg=(26,42,56), outline=(70, 100, 120)):
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    tw, th = r - l, b - t
    w, h = tw + pad_x * 2, th + pad_y * 2
    _rounded_rect(draw, (x, y, x + w, y + h), 14, fill=bg, outline=outline, width=2)
    draw.text((x + pad_x, y + pad_y), text, font=font, fill=fg)
    return w, h

def _progress(draw, x, y, w, h, pct, rail=(28,40,54), fill=(90, 200, 255)):
    r = h // 2
    _rounded_rect(draw, (x, y, x + w, y + h), r, fill=rail, outline=(64,86,108), width=2)
    fw = max(r, int(w * max(0.0, min(1.0, pct))))
    if fw > 0:
        _rounded_rect(draw, (x, y, x + fw, y + h), r, fill=fill)

def _avatar_circle(base, avatar_bytes, cx, cy, r, ring):
    d = r * 2
    ring_img = Image.new("RGBA", (d + 10, d + 10), (0, 0, 0, 0))
    ImageDraw.Draw(ring_img).ellipse((0, 0, d + 10, d + 10), outline=ring, width=6)
    base.alpha_composite(ring_img, (cx - r - 5, cy - r - 5))

    if avatar_bytes:
        try:
            av = Image.open(BytesIO(avatar_bytes)).convert("RGBA").resize((d, d), Image.LANCZOS)
            mask = Image.new("L", (d, d), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, d, d), fill=255)
            crop = Image.new("RGBA", (d, d))
            crop.paste(av, (0, 0), mask)
            base.alpha_composite(crop, (cx - r, cy - r))
            return
        except Exception:
            pass
    # fallback disk
    disk = Image.new("RGBA", (d, d), (36, 48, 64, 255))
    ImageDraw.Draw(disk).ellipse((0, 0, d, d), fill=(36, 48, 64))
    base.alpha_composite(disk, (cx - r, cy - r))
    draw = ImageDraw.Draw(base)
    draw.text((cx - r//4, cy - r//2), "E(", font=_load_font(r, "bold"), fill=WHITE)

def _text_w(draw, text, font):
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    return r - l

def _ellipsize(draw, text, font, max_w):
    if _text_w(draw, text, font) <= max_w:
        return text
    ell = "…"
    if _text_w(draw, ell, font) > max_w:
        return ""  # hopeless
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi) // 2
        s = text[:mid] + ell
        if _text_w(draw, s, font) <= max_w:
            lo = mid + 1
        else:
            hi = mid
    return text[:hi - 1] + ell

# ---------- Main ----------
def build_profile_card(
    user_name: str,
    rank: str,
    aspect: str | None,
    shards: int,
    core_progress: int,
    core_cap: int,
    avatar_bytes: bytes | None,
) -> bytes:
    W, H = 1200, 630
    img = Image.new("RGBA", (W, H), BG_TOP)
    # vertical tint
    overlay = Image.new("RGBA", (W, H), BG_BOT + (255,))
    img = Image.blend(img, overlay, 0.35)

    # vignette
    vignette = Image.new("L", (W, H), 0)
    vg = ImageDraw.Draw(vignette)
    vg.ellipse((-200, -100, W + 200, H + 260), fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(120))
    bg = Image.new("RGBA", (W, H), BG_TOP + (255,))
    img = Image.composite(img, bg, ImageOps.invert(vignette))

    draw = ImageDraw.Draw(img)
    theme = THEME.get(rank, THEME["default"])
    accent = theme["accent"]
    chip = theme["chip"]

    # Panels
    P = 28
    _rounded_rect(draw, (P, P, W - P, H - P), 24, fill=PANEL, outline=(50, 70, 90), width=2)
    _rounded_rect(draw, (P + 16, P + 16, W - P - 16, H - P - 16), 20, fill=PANEL_INNER, outline=(44, 60, 80), width=2)

    # Header
    draw.line([(P + 70, P + 60), (W - P - 70, P + 60)], fill=accent, width=6)
    title = "[ Spell Profile ]"
    draw.text((W // 2 - _text_w(draw, title, FONT_H1) // 2, P + 10), title, font=FONT_H1, fill=accent)

    # --- Auto layout frame ---
    gutter = 28
    left_x = P + 40
    top_y = P + 100
    right_margin = W - P - 40

    # Avatar block
    AV_R = 110
    avatar_center_x = left_x + AV_R
    avatar_center_y = top_y + AV_R
    _avatar_circle(img, avatar_bytes, avatar_center_x, avatar_center_y, AV_R, ring=accent)

    # Left text column starts after avatar + margin
    col_x = left_x + AV_R * 2 + 28
    col_w = max(400, int((W - col_x - 40) * 0.52))  # ~60% of remaining, min width

    # Name (ellipsize to col_w)
    name_text = _ellipsize(draw, user_name, FONT_NAME, col_w)
    draw.text((col_x, top_y), name_text, font=FONT_NAME, fill=TEXT)

    # Pills row(s)
    pills_y = top_y + 56
    rx_w, rx_h = _pill(draw, col_x, pills_y, f"Rank: {rank}", FONT_SMALL, fg=TEXT, bg=(26, 42, 56), outline=chip)

    ax_x = col_x + rx_w + 16
    ax_w_est = _text_w(draw, f"Aspect: {aspect or '—'}", FONT_SMALL) + 36
    # wrap aspect pill to next line if it would overflow
    if ax_x + ax_w_est > col_x + col_w:
        pills_y += rx_h + 10
        ax_x = col_x
    _pill(draw, ax_x, pills_y, f"Aspect: {aspect or '—'}", FONT_SMALL, fg=TEXT, bg=(26, 42, 56), outline=chip)

    # The left column baseline for sections
    section_y = pills_y + rx_h + 26

    # Shard block (kept compact; won’t overlap avatar)
    draw.text((col_x, section_y), "Shard Pouch", font=FONT_H2, fill=TEXT)
    draw.text((col_x, section_y + 46), f"{shards:,} shards", font=FONT_BODY, fill=TEXT_SOFT)

    # Core saturation
    cs_y = section_y + 110
    draw.text((col_x, cs_y), "Core Saturation", font=FONT_H2, fill=TEXT)
    bar_y = cs_y + 48
    bar_w = min(col_w, right_margin - col_x)  # keep within margin
    pct = 0.0 if core_cap <= 0 else min(1.0, core_progress / max(1, core_cap))
    _progress(draw, col_x, bar_y, bar_w, 36, pct, fill=accent)
    # numbers aligned to right edge of bar
    ratio_text = f"{core_progress:,}  /  {core_cap:,}"
    draw.text((col_x + bar_w - _text_w(draw, ratio_text, FONT_MONO), bar_y + 44), ratio_text, font=FONT_MONO, fill=TEXT_DIM)

    # Right side: System Readout — placed to the right margin (no overlap)
    sys_x = max(col_x + col_w + 18, avatar_center_x + AV_R + 40)  # closer than before
    sys_w = (right_margin - sys_x)
    sys_w = max(360, min(sys_w, 440))  # keep it compact
    sys_h = 360
    sys_y = top_y - 8

    _rounded_rect(draw, (sys_x, sys_y, sys_x + sys_w, sys_y + sys_h),
                  16, fill=PANEL, outline=(56, 78, 96), width=2)
    draw.text((sys_x + 18, sys_y + 8), "System Readout", font=FONT_H2, fill=accent)

    # labels + values sit tighter: value starts right after the label's rendered width
    def row(lbl: str, val: str, ry: int):
        label_x = sys_x + 20
        # draw label
        draw.text((label_x, ry), lbl, font=FONT_SMALL, fill=TEXT_SOFT)
        # measure label width; add small gutter
        l, t, r, b = draw.textbbox((0, 0), lbl, font=FONT_SMALL)
        value_x = label_x + (r - l) + 16  # << tighter spacing here
        draw.text((value_x, ry - 2), val, font=FONT_BODY, fill=WHITE)

    row("Soul Rank", rank,          sys_y + 64)
    row("Aspect",    aspect or "—", sys_y + 108)
    row("Shards",    f"{shards:,}", sys_y + 152)
    row("Status",    "Operational", sys_y + 196)

    # Footer
    footer = "[The Spell observes. Progress is recorded.]"
    draw.text((W // 2 - _text_w(draw, footer, FONT_BODY) // 2, H - P - 28), footer, font=FONT_BODY, fill=(84, 180, 228))

    # Export
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
