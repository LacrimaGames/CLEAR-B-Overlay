"""The overlays' look: their own (the default), or the Dashboard theme's ("Overlays follow the
Dashboard theme", Settings tab).

Only the frame of things follows a theme: backgrounds, borders, headings, text, and the
headings' font. What the colours mean stays the same in every theme, so a warning always looks
like a warning: running low (orange), critical and missing (red), HP and MP bars, debuff
frames, the buff bars' blue, the durability warning.

The overlays read their colours (floating.COLORS, the buff list's COLORS) and heading font
(HEAD) while drawing, so changing them here shows at the next refresh, about a tenth of a second.
"""
from . import floating as F
from ..buffs import overlay as L

# The keys a theme changes, in each table.
FLOATING_KEYS = ("bg", "border", "head", "text", "faint", "unlocked", "bar_bg")
LIST_KEYS = ("bg", "border", "head", "name", "unknown")
DEFAULT_FLOATING = {k: F.COLORS[k] for k in FLOATING_KEYS}
DEFAULT_LIST = {k: L.COLORS[k] for k in LIST_KEYS}

# Colour-blind mode (Settings: Overlays tab): the colours that mean something, from the
# Okabe-Ito palette, which stays apart for every kind of colour blindness: running out orange
# (not red), critical yellow, debuffs reddish purple, HP blue turning orange; and every icon
# gets a letter tag (F.BADGES), since some of the game's icons differ only in colour.
COLORBLIND_FLOATING = {"ok": "#56b4e9", "glow": "#e69f00", "low": "#e69f00", "blink": "#f0e442", "ready": "#56b4e9", "hp": "#3d8fd1", "hp_low": "#e69f00",
                       "debuff": "#cc79a7", "reflect": "#e69f00", "weak": "#56b4e9", "reflect_bg": "#a14a00",
                       "mine": "#f0e442", "resist": "#f0e442", "null": "#e69f00", "absorb": "#cc79a7"}
COLORBLIND_LIST = {"ok": "#2f8fc4", "warn": "#e69f00", "critical": "#f0e442", "missing": "#cc79a7",
                   "untimed": "#8a8f99", "missing_bg": "#2a1a26"}
MEANING_FLOATING = {k: F.COLORS[k] for k in COLORBLIND_FLOATING}
MEANING_LIST = {k: L.COLORS[k] for k in COLORBLIND_LIST}
HEAD = F.HEAD                         # the headings' font family (sizes stay)
DEFAULT_HEAD = HEAD["family"]


def _mix(a, b, share):
    """Colour `a` moved `share` of the way to `b`."""
    x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * share) for p, q in zip(x, y))


def palette(theme):
    """{floating key: colour}, {list key: colour}, heading font family for a dashboard Theme."""
    floating = {"bg": theme.panel, "border": theme.line, "head": theme.accent, "text": theme.text,
                "faint": theme.muted, "unlocked": theme.accent2, "bar_bg": _mix(theme.panel, theme.text, 0.08)}
    listed = {"bg": theme.panel, "border": theme.line, "head": theme.accent, "name": theme.text,
              "unknown": theme.muted}
    return floating, listed, theme.head_font


def default_colors(colorblind=False):
    """(running low, blinking) colours, as the overlays have them unless the player chose others."""
    meaning = COLORBLIND_LIST if colorblind else MEANING_LIST
    return meaning["warn"], meaning["critical"]


def apply(theme=None, colorblind=False, warn=None, blink=None, short_warn=None, short_blink=None):
    """The overlays in `theme`'s look (a dashboard Theme), or their own with None; with
    `colorblind`, their meaning colours from the colour-blind palette and letter tags on icons.
    `warn` and `blink`: the colours chosen for buffs running low and about to end (Buff list tab);
    `short_warn` and `short_blink`: for short buffs and debuffs (Rotation bar tab)."""
    if theme is None:
        floating, listed, head = DEFAULT_FLOATING, DEFAULT_LIST, DEFAULT_HEAD
    else:
        floating, listed, head = palette(theme)
    F.COLORS.update(floating)
    L.COLORS.update(listed)
    F.COLORS.update(COLORBLIND_FLOATING if colorblind else MEANING_FLOATING)
    L.COLORS.update(COLORBLIND_LIST if colorblind else MEANING_LIST)
    if warn:
        L.COLORS["warn"] = F.COLORS["low"] = warn
    if blink:
        L.COLORS["critical"] = F.COLORS["blink"] = blink
    default_warn, default_blink = default_colors(colorblind)
    L.COLORS["short_warn"] = F.COLORS["short_low"] = short_warn or default_warn
    L.COLORS["short_critical"] = F.COLORS["short_blink"] = short_blink or default_blink
    F.BADGES["on"] = bool(colorblind)
    HEAD["family"] = head


def head_font(size, bold=True):
    """The headings' font as a Tk font description."""
    return (HEAD["family"], size, "bold") if bold else (HEAD["family"], size)
