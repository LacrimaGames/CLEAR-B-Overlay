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


def apply(theme=None):
    """The overlays in `theme`'s look (a dashboard Theme), or their own with None."""
    if theme is None:
        floating, listed, head = DEFAULT_FLOATING, DEFAULT_LIST, DEFAULT_HEAD
    else:
        floating, listed, head = palette(theme)
    F.COLORS.update(floating)
    L.COLORS.update(listed)
    HEAD["family"] = head


def head_font(size, bold=True):
    """The headings' font as a Tk font description."""
    return (HEAD["family"], size, "bold") if bold else (HEAD["family"], size)
