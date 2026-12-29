"""What goes on top of a dungeon map's picture (mapart.py), drawn on a canvas: the enemies, you, and the
places of a step. The small room map (overlays/enemies_left.py) and the Dungeon Guide (popup.py) share it."""
import math

from ..overlays.floating import COLORS
from ..overlays.panel import NOW, STEP_BG, STEP_FG
from . import mapart as MA

EDGE = "#000000"
DOOR = "#%02x%02x%02x" % MA.GATE
YOU = "#ffffff"
ALLY = COLORS["mine"]
DOT = 4.0                     # an enemy's dot: its radius in pixels, at size 1


def enemies(c, view, x, y, foes, k=1.0, ring=False):
    """`foes`: [(rooms.Foe, optional?)] as dots, red for those you have to beat, orange for optional ones.
    `ring`: the last one gets a circle around it, to be found at a glance."""
    r = DOT * k
    for foe, optional in foes:
        if not view.shows(foe.x, foe.y):
            continue
        a, b = view.at(foe.x, foe.y)
        a, b = x + a, y + b
        color = COLORS["low"] if optional else COLORS["blink"]
        if ring:
            c.create_oval(a - 2.6 * r, b - 2.6 * r, a + 2.6 * r, b + 2.6 * r, outline=color, width=2)
        c.create_oval(a - r, b - r, a + r, b + r, fill=color, outline=EDGE)


def allies(c, view, x, y, foes, k=1.0, label=None, font=None):
    """`foes`: the rooms.Foe of those who fight on your side, as dots of their own colour."""
    r = DOT * k
    for foe in foes:
        if not view.shows(foe.x, foe.y):
            continue
        a, b = view.at(foe.x, foe.y)
        a, b = x + a, y + b
        c.create_oval(a - r, b - r, a + r, b + r, fill=ALLY, outline=EDGE)
        if label and font is not None:
            high = b - r - 2 - font.metrics("linespace") / 2          # (over it: yours is under you)
            said(c, a, high if high > y + 6 else b + r + 2 + font.metrics("linespace") / 2, label, ALLY, font)


def you(c, view, x, y, me, heading, k=1.0, label=None, font=None):
    """Your character: an arrow the way you last went."""
    if me is None or not view.shows(*me):
        return
    a, b = view.at(*me)
    a, b, r = x + a, y + b, 8 * k
    turn = -math.pi / 2 if heading is None else heading
    at = lambda angle, far: (a + math.cos(turn + angle) * far, b + math.sin(turn + angle) * far)
    c.create_polygon(*at(0, r), *at(2.5, r * 0.85), *at(math.pi, r * 0.35), *at(-2.5, r * 0.85), fill=YOU, outline=EDGE)
    if label and font is not None:
        low = b + r + 2 + font.metrics("linespace") / 2
        said(c, a, low if low < y + view.h - 6 else b - r - 2 - font.metrics("linespace") / 2, label, YOU, font)


def mark(c, look, badge, x, y, r, font):
    """A place on the map. `look`: "start"; "done" (a pack that is beaten); of the step shown: "pack", "square"
    (a door, a switch, ...), "place"; "later": a pack of another step. `badge`: what is in its circle."""
    if look == "start":
        c.create_oval(x - 5, y - 5, x + 5, y + 5, outline=EDGE, width=4)
        c.create_oval(x - 5, y - 5, x + 5, y + 5, outline=YOU, width=2)
        return
    if look == "square":
        c.create_rectangle(x - 5, y - 5, x + 5, y + 5, fill=NOW, outline=EDGE)
        return
    if look in ("pack", "place"):
        c.create_oval(x - r - 3, y - r - 3, x + r + 3, y + r + 3, outline=NOW, width=2)
    fill, ink = {"done": (COLORS["ready"], "#06281a"), "later": (STEP_BG, STEP_FG)}.get(look, (NOW, "#2a1800"))
    c.create_oval(x - r, y - r, x + r, y + r, fill=fill, outline=EDGE)
    c.create_text(x, y, text="✓" if look == "done" else badge, fill=ink, font=font)


def said(c, x, y, text, color, font, anchor="center"):
    """A label with a dark edge, readable on floor and walls."""
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        c.create_text(x + dx, y + dy, text=text, fill=EDGE, font=font, anchor=anchor)
    c.create_text(x, y, text=text, fill=color, font=font, anchor=anchor)
