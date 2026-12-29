"""The Target Marker: shows which demon in the game is your target, on the demon itself.

Three looks (marker_style): a ring at its feet with an arrow and its HP over its head; corners
around all of it; a name plate over its head. While the target is out of view, an arrow at the edge
of the game window points to it (marker_offscreen). On enemies only: not on players or NPCs. Under its
feet, your skills and your demon's with what Skill Range and Skill Colours have to say about them
(marker_skills; skill_range.py).

Read only, like every overlay: where the demon stands and the game's camera (Eye), which together
say where on the screen it is. Nothing is clicked or targeted. The game draws both anew with every
picture, so the marker is moved about 60 times a second (App._marker_tick), which takes two reads of
under 100 bytes each; what it says (name, HP, distance) is drawn again only as it changes.

It is made of small windows (Bit), each let through by the mouse always: one large window over the
demon would have to be redrawn whenever the demon looks larger or smaller. It has no place of its
own to drag, and no ⚙: its settings are on the Overlays tab, Target Marker.
"""
import logging
import math
import struct
import time
import tkinter as tk
from collections import namedtuple

from .. import plugins as PG
from .. import theme as T
from .. import world
from ..winutil import (client_origin_and_size, keep_on_top, move_window, not_closable, overlay_style, put_under,
                       wine_mode)
from . import skill_range as SR
from .floating import COLORS, KEY, Floating

log = logging.getLogger("marker")

STYLES = ("ring", "corners", "plate")        # (the first is the default)
COLOR = "#3fe0ff"                            # its colour, until one is picked (color_marker)
EDGE = "#000000"                             # the dark line around it, readable on anything

ID_AT, PLACE_AT = 32, 104                    # in an entity's object: its number; x, y, z (floats)
CAMERA_EVERY = 3.0                           # seconds between looks for the camera's address (4 ms each)
LOST_EVERY = 0.25                            # ... for an entity's object that isn't where it was
TARGET_EVERY = 0.05                          # ... for the target, with the target frame off
UNIT_EVERY = 0.5                             # ... for its name and HP then
SAYS_EVERY = 0.1                             # ... between new numbers on the marker
BODY_EVERY = 0.6                             # ... between looks at how large a kind of demon is (7 ms each)
BODY_LOOKS = 7                               # ... until it is known this well
FAILED_AGAIN = 60.0                          # ... between two log lines of the same failure

BODY = (170.0, 60.0)                         # a demon not looked at yet: its height, half its width
GAP = 24                                     # pixels from its head to the marker: the game's name is there
MARGIN = 8                                   # pixels kept from the game window's edge
BACK_IN = 24                                 # pixels inside it before "out of view" ends
EDGE_WAIT = 0.6                              # seconds out of view before the arrow at the edge shows (of the times a
#                                              target left the view, three of four ended sooner)
STEP = 32                                    # the ring's window grows and shrinks in steps of this
SKILL, SKILL_GAP, UNDER = 34, 4, 8           # a skill in the rows under its feet, between two, and above the rows

Info = namedtuple("Info", "name hp max_hp far far_color", defaults=(None, None))


def fraction(info):
    return max(0.0, min(1.0, info.hp / info.max_hp)) if info.hp is not None and info.max_hp else None


def percent(info):
    f = fraction(info)
    return "" if f is None else f"{f * 100:.0f}%"


# ------------------------------------------------------------ where it is on the screen

class View:
    """The game's camera at one moment, for a picture `w` x `h`: its 16 numbers `m` turn a point of the
    game's world into one on the screen."""

    def __init__(self, m, w, h):
        self.m, self.w, self.h = m, w, h

    def clip(self, x, y, z):
        """(right, up, depth) of a point, not yet divided by its depth; depth <= 0: behind the camera."""
        m = self.m
        return (m[0] * x + m[1] * y + m[2] * z + m[3], m[4] * x + m[5] * y + m[6] * z + m[7],
                m[12] * x + m[13] * y + m[14] * z + m[15])

    def point(self, x, y, z):
        """(x, y) in the picture, or None behind the camera."""
        cx, cy, depth = self.clip(x, y, z)
        if depth <= 1e-3:
            return None
        return (cx / depth + 1) / 2 * self.w, (1 - cy / depth) / 2 * self.h

    def across(self, x, y, z):
        """How many pixels one unit of the world is wide, there."""
        depth = self.clip(x, y, z)[2]
        return math.hypot(*self.m[:3]) / depth * self.w / 2 if depth > 1e-3 else 0.0

    def ring(self, x, y, z, r):
        """(middle x, middle y, half its width, half its height) of a circle on the ground, or None."""
        ahead = math.hypot(self.m[12], self.m[13])
        if ahead < 1e-6:                      # (looking straight down: a circle)
            at, rx = self.point(x, y, z), self.across(x, y, z) * r
            return at and (*at, rx, rx)
        dx, dy = self.m[12] / ahead * r, self.m[13] / ahead * r
        far, near = self.point(x + dx, y + dy, z), self.point(x - dx, y - dy, z)
        at = self.point(x, y, z)
        if not (far and near and at):
            return None
        return at[0], (far[1] + near[1]) / 2, self.across(x, y, z) * r, abs(near[1] - far[1]) / 2

    def toward(self, x, y, z):
        """The direction (right, down) on the screen from its middle to a point out of view. What is
        behind the camera is below: you turn around for it."""
        cx, cy, depth = self.clip(x, y, z)
        dx, dy = cx * self.w, -cy * self.h
        return (dx, dy) if depth > 1e-3 else (dx, abs(dy))


def edge_spot(dx, dy, w, h, size, margin=MARGIN):
    """Where the arrow for a target out of view goes on a game window `w` x `h`, for direction (dx, dy):
    (side, x, y); `size(side)` gives the size it has there."""
    if not dx and not dy:
        dy = 1.0
    across = (w / 2) / abs(dx) if dx else math.inf
    down = (h / 2) / abs(dy) if dy else math.inf
    t = min(across, down)
    x, y = w / 2 + dx * t, h / 2 + dy * t
    side = ("right" if dx > 0 else "left") if across <= down else ("down" if dy > 0 else "up")
    bw, bh = size(side)
    left = {"left": margin, "right": w - margin - bw}.get(side, x - bw / 2)
    top = {"up": margin, "down": h - margin - bh}.get(side, y - bh / 2)
    return side, keep_in(left, bw, w, margin), keep_in(top, bh, h, margin)


def keep_in(at, size, room, margin=MARGIN):
    """`at`, moved so that `size` pixels from there stay within `room`."""
    return max(margin, min(at, room - margin - size))


class Bodies:
    """How large each kind of demon is: (height, half its width), learned from the points its body is
    made of, as the game has them for the mouse (Reads.hit_spheres). The middle of a few looks: a
    demon that attacks or lies on the ground is taller, or flatter, than it stands."""

    def __init__(self):
        self.seen, self.at = {}, {}

    def of(self, dtype):
        looks = self.seen.get(dtype)
        if not looks:
            return BODY
        middle = len(looks) // 2
        return sorted(h for h, _ in looks)[middle], sorted(r for _, r in looks)[middle]

    def wants(self, dtype, now):
        return len(self.seen.get(dtype, ())) < BODY_LOOKS and now - self.at.get(dtype, -BODY_EVERY) >= BODY_EVERY

    def look(self, reads, eid, dtype, ground, now):
        """One look at entity `eid`, of kind `dtype`, standing at height `ground`."""
        self.at[dtype] = now
        got = reads.hit_spheres(eid)
        size = self.measure([at for _, at in got["spheres"]], ground) if got and got.get("spheres") else None
        if size is not None:
            self.seen.setdefault(dtype, []).append(size)

    @staticmethod
    def measure(points, ground):
        """(height, half its width) of a body made of `points`, or None for one that makes no sense."""
        if len(points) < 2:
            return None
        height = max(z for _, _, z in points) - ground
        cx, cy = (sum(p[i] for p in points) / len(points) for i in (0, 1))
        out = sorted(math.hypot(x - cx, y - cy) for x, y, _ in points)
        half = out[int((len(out) - 1) * 0.85)]       # (not the tip of a tail or a wing)
        if not (0 < height < 5000 and half < 5000):
            return None
        return height, max(half, height * 0.2, 25.0)


class Eye:
    """One client's camera and where its entities stand, read straight from their objects: under
    100 bytes each. (The bundle's own calls find the objects anew every time, 2 to 4 ms.)"""

    def __init__(self, client):
        self.client = client
        self.camera, self.camera_at = None, -math.inf
        self.player, self.player_at = None, -math.inf
        self.manager, self.objects, self.lost = None, {}, {}

    def matrix(self, now):
        """The camera's 16 numbers now, or None."""
        from .. import bundle as B
        reads, m = self.client.reads, self.client.mem
        if now - self.camera_at >= CAMERA_EVERY:
            self.camera_at = now
            self.camera = reads.camera()["camera"]
        if not self.camera:
            return None
        try:
            numbers = struct.unpack("<16f", m.read(self.camera + B.reads.WORLD_TO_SCREEN, 64))
        except Exception:
            self.camera_at = min(self.camera_at, now - CAMERA_EVERY + LOST_EVERY)     # (gone: looked for soon)
            raise
        return numbers if all(map(math.isfinite, numbers)) else None

    def target(self, now):
        """The number of the entity your character has targeted (-1: none), or None."""
        from .. import bundle as B
        if self.player is None or now - self.player_at >= CAMERA_EVERY:
            self.player_at = now
            self.player = self.client.reads.subsystem(B.reads.PLAYER)
        return struct.unpack("<i", self.client.mem.read(self.player + B.reads.PLAYER_TARGET, 4))[0]

    def place(self, eid, now):
        """(x, y, z) where entity `eid` stands, or None: out of the client's reach."""
        found = self._read(eid, self.objects.get(eid))
        if found is None and now - self.lost.get(eid, -math.inf) >= LOST_EVERY:
            self.lost = {eid: now, **{k: v for k, v in self.lost.items() if now - v < LOST_EVERY}}
            self.objects = {k: v for k, v in list(self.objects.items())[-3:] if k != eid}
            at = self._find(eid)
            found = self._read(eid, at)
            if found is not None:
                self.objects[eid] = at
        return found

    def object(self, eid, now):
        """Where entity `eid`'s object is, or None."""
        return self.objects.get(eid) if self.place(eid, now) is not None else None

    def _read(self, eid, at):
        if not at:
            return None
        try:
            raw = self.client.mem.read(at + ID_AT, PLACE_AT + 12 - ID_AT)
        except Exception:
            return None
        if struct.unpack_from("<I", raw, 0)[0] != eid:         # (another's object now)
            return None
        place = struct.unpack_from("<3f", raw, PLACE_AT - ID_AT)
        return place if all(map(math.isfinite, place)) else None

    def _find(self, eid):
        from .. import bundle as B
        reads = self.client.reads
        for again in (False, True):
            if self.manager is None or again:
                self.manager = reads.subsystem(B.reads.ENTITY_MANAGER)
            try:
                at = reads._entity(self.manager, eid)
            except Exception:
                at = None
            if at:
                return at
        return None


# ------------------------------------------------------------ what it looks like
#
# Drawn into the marker's windows, and into the Overlays tab's preview: at (x, y) of canvas `c`,
# `k` times as large as usual, in `color`; `font(size, bold)` gives the fonts.

def px(v, k):
    return max(1, round(v * k))


def _fonts(font, k):
    return font(max(6, round(10 * k)), True), font(max(6, round(9 * k)), True), font(max(6, round(8 * k)), False)


def _short(text, font, room):
    if font.measure(text) <= room:
        return text
    while text and font.measure(text + "…") > room:
        text = text[:-1]
    return text.rstrip() + "…"


def _hp(c, x, y, w, h, f):
    c.create_rectangle(x, y, x + w, y + h, fill=COLORS["bar_bg"], outline="")
    if f:
        c.create_rectangle(x, y, x + max(1, w * f), y + h, fill=COLORS["hp_low"] if f <= 0.3 else COLORS["hp"],
                           outline="")


def draw_ring(c, x, y, rx, ry, k, color):
    """The ring at its feet, its middle at (x, y)."""
    for width, col in ((px(8, k), EDGE), (px(4, k), color)):
        c.create_oval(x - rx, y - ry, x + rx, y + ry, outline=col, width=width)


def corner_size(k):
    """(a corner's window, how far its point is from the window's edge, how long its arms are)."""
    pad = px(4, k)
    return px(22, k) + 2 * pad, pad, px(22, k)


def draw_corner(c, x, y, sx, sy, k, color):
    """One corner with its point at (x, y), its arms toward (sx, sy)."""
    arm = px(22, k)
    points = (x + sx * arm, y, x, y, x, y + sy * arm)
    for width, col in ((px(4, k) + 3, EDGE), (px(4, k), color)):
        c.create_line(*points, fill=col, width=width, capstyle="projecting", joinstyle="miter")


CORNERS = ((1, 1), (-1, 1), (1, -1), (-1, -1))       # left and top, right and top, left and bottom, ...


def _tag_text(info, font, k):
    big, bold, _ = _fonts(font, k)
    name, right = _short(info.name, big, px(150, k)), percent(info)
    return name, right, big.measure(name) + (bold.measure(right) + px(12, k) if right else 0) + 2 * px(8, k)


def head_size(style, info, font, k):
    """(w, h) of what is over the target's head in `style`."""
    if style == "plate":
        return px(200, k), px(44, k) + px(15, k)
    _, _, w = _tag_text(info, font, k)
    return w, px(22, k) + (px(24, k) if style == "ring" else px(6, k))


def draw_head(c, style, info, font, k, color, x=0, y=0):
    """What is over the target's head: its name and HP; its lowest point is what points at it."""
    w, h = head_size(style, info, font, k)
    big, bold, small = _fonts(font, k)
    if style == "plate":
        body, mid, tip = px(44, k), x + w / 2, px(13, k)
        c.create_polygon(x + 1, y + 1, x + w - 2, y + 1, x + w - 2, y + body, mid + tip, y + body, mid, y + h - 2,
                         mid - tip, y + body, x + 1, y + body, fill=COLORS["bg"], outline=color, width=2)
        line, right = y + px(13, k), x + w - px(9, k)
        c.create_text(right, line, text=percent(info), anchor="e", fill=COLORS["text"], font=big)
        right -= big.measure("100%") + px(6, k)
        if info.far is not None:
            c.create_text(right, line, text=info.far, anchor="e", fill=info.far_color or COLORS["head"], font=small)
            right -= small.measure(info.far) + px(6, k)
        c.create_text(x + px(9, k), line, text=_short(info.name, big, right - x - px(9, k)), anchor="w",
                      fill=COLORS["text"], font=big)
        bx, by, bw, bh = x + px(8, k), y + px(25, k), w - 2 * px(8, k), px(13, k)
        _hp(c, bx, by, bw, bh, fraction(info))
        if info.hp is not None and info.max_hp:
            tiny = font(max(6, round(7 * k)), True)
            text = f"{info.hp:,} / {info.max_hp:,}"
            for dx, dy, col in ((1, 1, COLORS["shadow"]), (0, 0, COLORS["text"])):
                c.create_text(bx + bw / 2 + dx, by + bh / 2 + dy, text=text, fill=col, font=tiny)
        return w, h
    name, right, _ = _tag_text(info, font, k)
    box = px(22, k) + (px(6, k) if style == "corners" else 0)
    c.create_rectangle(x, y, x + w - 1, y + box - 1, fill=COLORS["bg"], outline=color)
    c.create_text(x + px(8, k), y + px(11, k), text=name, anchor="w", fill=COLORS["text"], font=big)
    if right:
        c.create_text(x + w - px(8, k), y + px(11, k), text=right, anchor="e", fill=color, font=bold)
    if style == "corners":
        _hp(c, x + px(6, k), y + px(21, k), w - 2 * px(6, k), px(4, k), fraction(info))
    else:
        mid, s = x + w / 2, px(15, k)
        c.create_polygon(mid - s, y + box + px(5, k), mid + s, y + box + px(5, k), mid, y + h - 2, fill=color,
                         outline=EDGE, width=2)
    return w, h


def edge_size(side, k):
    """(w, h) of the arrow and box for a target out of view at that side of the game window."""
    bw, bh, arrow, gap = px(118, k), px(44, k), px(24, k), px(8, k)
    return (arrow + gap + bw, bh) if side in ("left", "right") else (bw, bh + gap + arrow)


def draw_edge(c, side, info, font, k, color, x=0, y=0):
    """The arrow to a target out of view, and its name, HP and distance."""
    w, h = edge_size(side, k)
    big, bold, small = _fonts(font, k)
    bw, bh, arrow, half = px(118, k), px(44, k), px(24, k), px(20, k)
    mx, my = x + w / 2, y + h / 2
    tip, base = {"left": ((x + 1, my), (x + arrow, my - half, x + arrow, my + half)),
                 "right": ((x + w - 2, my), (x + w - arrow, my - half, x + w - arrow, my + half)),
                 "up": ((mx, y + 1), (mx - half, y + arrow, mx + half, y + arrow)),
                 "down": ((mx, y + h - 2), (mx - half, y + h - arrow, mx + half, y + h - arrow))}[side]
    c.create_polygon(*tip, *base, fill=color, outline=EDGE, width=2)
    bx, by = x + (w - bw if side == "left" else 0), y + (h - bh if side == "up" else 0)
    c.create_rectangle(bx, by, bx + bw - 1, by + bh - 1, fill=COLORS["bg"], outline=color)
    right = percent(info)
    c.create_text(bx + bw - px(8, k), by + px(12, k), text=right, anchor="e", fill=color, font=bold)
    room = bw - 3 * px(8, k) - bold.measure(right)
    c.create_text(bx + px(8, k), by + px(12, k), text=_short(info.name, big, room), anchor="w", fill=COLORS["text"],
                  font=big)
    _hp(c, bx + px(8, k), by + px(22, k), bw - 2 * px(8, k), px(4, k), fraction(info))
    if info.far is not None:
        c.create_text(bx + px(8, k), by + px(35, k), text=info.far, anchor="w", fill=info.far_color or COLORS["head"],
                      font=small)
    return w, h


def skills_size(rows, k):
    """(w, h) of the rows of skills under the target."""
    size, gap = px(SKILL, k), px(SKILL_GAP, k)
    return max(map(len, rows)) * (size + gap) - gap, len(rows) * (size + gap) - gap


def draw_skills(c, rows, font, k, icon, style, colour, x=0, y=0):
    """The rows of skills (skill_range.Shown), each in the middle; `icon(number, size)` gives the pictures,
    `colour(kind)` the colours."""
    size, gap = px(SKILL, k), px(SKILL_GAP, k)
    w, h = skills_size(rows, k)
    for row in rows:
        at = x + (w - len(row) * (size + gap) + gap) // 2
        for skill in row:
            c.create_rectangle(at, y, at + size - 1, y + size - 1, fill=COLORS["bg"], outline=EDGE)
            c.create_image(at + 1, y + 1, image=icon(skill.icon, size - 2), anchor="nw")
            SR.draw_skill(c, at, y, size, font, skill.far, skill.kind, style, skill.kind and colour(skill.kind))
            at += size + gap
        y += size + gap
    return w, h


# ------------------------------------------------------------ its windows

class Bit:
    """One small window of the marker, always let through by the mouse. What reaches over the game
    window's edge is cut off there: next to it is another program, or the other screen."""

    def __init__(self, root, name, top=None, canvas=None, others=list):
        self.top, self.others = top, others      # (others(): the overlays it goes under)
        if top is None:
            self.top = tk.Toplevel(root)
            self.top.title(f"CLEAR-B Overlay: target marker ({name})")
            self.top.overrideredirect(True)
            not_closable(self.top)
            self.top.attributes("-topmost", True)
            self.top.configure(bg=KEY)
            self.top.attributes("-transparentcolor", KEY)
        self.canvas = canvas or T.ReusingCanvas(self.top, bd=0, highlightthickness=0, bg=KEY, width=10, height=10)
        self.canvas.pack_forget()
        self.canvas.place(x=0, y=0)
        # (Windows has the window only from here on: before that, put() would let the mouse through
        # another one, and this one would take clicks)
        self.top.update_idletasks()
        self.top.withdraw()
        self.shown, self.drawn, self.size, self.at, self.cut = False, None, None, None, (0, 0)

    def draw(self, what, w, h, paint):
        """Draw it again if it isn't `what` it shows already; `w` x `h` pixels, by paint(canvas)."""
        if what == self.drawn:
            return
        c = self.canvas
        c.delete("all")
        c.configure(width=w, height=h)
        paint(c)
        c.finish()
        self.drawn, self.w, self.h = what, w, h

    def put(self, x, y, area):
        """Show it at (x, y) of the game window, whose inside is `area` (x, y, w, h) on the screen."""
        ox, oy, cw, ch = area
        x, y = round(x), round(y)
        x0, y0, x1, y1 = max(0, x), max(0, y), min(cw, x + self.w), min(ch, y + self.h)
        if x1 <= x0 or y1 <= y0:
            self.hide()
            return
        cut, size, at = (x0 - x, y0 - y), (x1 - x0, y1 - y0), (ox + x0, oy + y0)
        if cut != self.cut:
            self.cut = cut
            self.canvas.place(x=-cut[0], y=-cut[1])
        if size != self.size:
            self.top.geometry(f"{size[0]}x{size[1]}+{at[0]}+{at[1]}")
        if size != self.size or at != self.at:
            move_window(self.top, *at, on_top=False)
            self.size, self.at = size, at
        if not self.shown:
            self.shown = True
            self.top.deiconify()
            overlay_style(self.top, click_through=True)
            put_under(self.top, self.others())

    def hide(self):
        if self.shown:
            self.shown = False
            self.top.withdraw()


class TargetMarker(Floating):
    title = "CLEAR-B Overlay: target marker"
    kind = "marker"
    header = False

    def __init__(self, overlay):
        super().__init__(overlay)
        self.eye, self.bodies = Eye(overlay.client), Bodies()
        self.bits = {"head": Bit(self.app.root, "head", self.top, self.canvas, others=self._others)}
        self.allowed = False             # the overlays show (show() and hide(), a few times a second)
        self.own = (None, -math.inf, None, -math.inf)   # (target's number, looked at; its Unit, read): frame off
        self.says = None                 # (entity, when, Info): the numbers on it
        self.row = None                  # (entity, when, rows): the skills under it
        self.out = False                 # the target is out of view
        self.out_since = None            # (target's number, when it went out of view): the arrow waits EDGE_WAIT
        self.failed = {}

    def beside(self):
        """It goes where the target is (Arrange overlays leaves it out)."""
        return True

    def enabled(self):
        return bool(self.settings().get("marker_enabled", True))

    def has_content(self):
        return self.visible

    def color(self):
        return getattr(self.app, "settings", {}).get("color_marker") or COLOR

    def scale(self, s):
        return s.get("marker_size", 100) / 100

    def points(self, s):
        """Whether it points to a target out of view."""
        return bool(s.get("marker_offscreen", True))

    # ------------------------------------------------------------ the target

    def place(self, unit, now):
        """(x, y, z) where the target stands, or None."""
        return self.eye.place(unit.eid, now)

    def measured(self, unit, place, now):
        """(its height, half its width): the kind's, looked at now and then."""
        if self.bodies.wants(unit.demon_type, now):
            self.bodies.look(self.overlay.client.reads, unit.eid, unit.demon_type, place[2], now)
        return self.bodies.of(unit.demon_type)

    def target(self, now):
        """The target as a world.Unit, if it is an enemy that lives. The target frame's, or, with that
        one off (or its plugin), read here."""
        frame = self.overlay.target
        if frame.enabled() and PG.kind_on(self.app, "target"):
            unit = frame.unit
        else:
            unit = self._own_target(now)
        if unit is None or unit.demon_type is None or (unit.hp is not None and unit.hp <= 0):
            return None
        return unit

    def _own_target(self, now):
        eid, looked, unit, read = self.own
        if now - looked >= TARGET_EVERY:
            was, looked = eid, now
            eid = self.eye.target(now)
            if eid != was or (now - read >= UNIT_EVERY and eid is not None and eid >= 0):
                unit, read = world.target(self.overlay.client), now
            self.own = (eid, looked, unit, read)
        return unit

    def info(self, unit, place, now):
        """What it says about the target, read again every SAYS_EVERY seconds; None: it has died."""
        says = self.says
        if says is not None and says[0] == unit.eid and 0 <= now - says[1] < SAYS_EVERY:
            return says[2]
        hp, max_hp = unit.hp, unit.max_hp
        if unit.record:
            try:
                top, left = struct.unpack("<ii", self.overlay.client.mem.read(unit.record + world.MAX_HP_AT, 8))
                if top == max_hp and 0 <= left <= top:
                    hp = left                     # (fresher than the target frame's, read twice a second)
            except Exception:
                pass
        info = None
        if hp is None or hp > 0:
            me = getattr(self.overlay, "me", None)
            mine = self.eye.place(me, now) if me is not None else None
            far = color = None
            if mine is not None:
                d = math.hypot(place[0] - mine[0], place[1] - mine[1])
                most = self.settings().get("target_range", 0) or 0
                far = f"↔ {d:.0f}"
                color = (COLORS["blink"] if d > most else COLORS["ready"]) if most > 0 else None
            info = Info(unit.name, hp, max_hp, far, color)
        self.says = (unit.eid, now, info)
        return info

    def skills(self, eid, now):
        """The rows of skills to show under the target, looked at again every SAYS_EVERY seconds."""
        row = self.row
        if row is None or row[0] != eid or not 0 <= now - row[1] < SAYS_EVERY:
            marks = getattr(self.overlay, "skill_range", None)
            row = self.row = (eid, now, marks.at_the_target(now) if marks is not None else ())
        return row[2]

    # ------------------------------------------------------------ every tick, and 60 times a second

    def show(self):
        """The overlays show now (BuffOverlay's tick): follow() may move it from here on. Not while
        they're unlocked: it would be in the way of dragging them."""
        self.allowed = PG.kind_on(self.app, self.kind) and self.enabled() and not self.overlay.unlocked
        if not self.allowed:
            self.hide()
        elif wine_mode() and self.visible:
            for bit in self.bits.values():       # (there a window can drop behind the game)
                if bit.shown:
                    keep_on_top(bit.top)

    def hide(self):
        self.allowed = self.out = False
        self.out_since = None
        self._put_away()

    def _put_away(self, but=()):
        for name, bit in self.bits.items():
            if name not in but:
                bit.hide()
        self.visible = self.bits["head"].shown

    def follow(self, now=None):
        """Put it where the target is now; False: there is nothing to follow."""
        if not self.allowed:
            return False
        now = time.monotonic() if now is None else now
        try:
            shown = self._follow(now)
        except Exception as e:                   # (memory moving under us, a loading screen)
            key = f"{type(e).__name__}: {e}"
            if now - self.failed.get(key, -math.inf) >= FAILED_AGAIN:
                self.failed[key] = now
                log.debug("%s: the target can't be followed: %s", self.overlay.client.label(), key)
            shown = False
        if not shown:
            self._put_away()
        return shown

    def _follow(self, now):
        unit = self.target(now)
        if unit is None:
            return False
        client = self.overlay.client
        place, numbers = self.place(unit, now), self.eye.matrix(now)
        area = client_origin_and_size(client.hwnd)
        if place is None or numbers is None or area[2] < 100 or area[3] < 100:
            return False
        height, half = self.measured(unit, place, now)
        info = self.info(unit, place, now)
        if info is None:
            return False
        view = View(numbers, area[2], area[3])
        x, y, z = place
        self.out = self.out_of_view(view.point(x, y, z + height / 2), area)
        s = self.settings()
        k, color = self.scale(s), self.color()
        if not self.out:
            self.out_since = None
        elif self.out_since is None or self.out_since[0] != unit.eid:
            self.out_since = (unit.eid, now)
        if self.out:
            if not self.points(s):
                return False
            if now - self.out_since[1] < EDGE_WAIT:      # (back in view in a moment, mostly: no arrow for that)
                self._put_away()
                return True
            self._point(view.toward(x, y, z + height / 2), info, k, color, area)
        else:
            self._mark(view, place, height, half, info, s.get("marker_style", STYLES[0]), k, color, area,
                       self.skills(unit.eid, now))
        self.visible = self.bits["head"].shown
        return True

    def out_of_view(self, middle, area):
        """Whether the middle of the target is outside the game window (a little inside it still, once it
        was outside: no flicker at the edge)."""
        inside = BACK_IN if self.out else 0
        return middle is None or not (inside <= middle[0] < area[2] - inside and inside <= middle[1] < area[3] - inside)

    def _bit(self, name):
        if name not in self.bits:
            self.bits[name] = Bit(self.app.root, name, others=self._others)
        return self.bits[name]

    def _others(self):
        """The windows of the other overlays that show: the marker never covers what they say."""
        parts = (self.overlay, *(getattr(self.overlay, "floating", None) or ()))
        return [p.top for p in parts if p is not self and getattr(p, "visible", False)]

    def _point(self, direction, info, k, color, area):
        side, x, y = edge_spot(*direction, area[2], area[3], lambda side: edge_size(side, k))
        head = self.bits["head"]
        head.draw(("edge", side, info, k, color), *edge_size(side, k),
                  lambda c: draw_edge(c, side, info, self.font, k, color))
        head.put(x, y, area)
        self._put_away(but=("head",))

    def _mark(self, view, place, height, half, info, style, k, color, area, rows=()):
        x, y, z = place
        feet, top = view.point(x, y, z), view.point(x, y, z + height)
        if feet is None or top is None:
            self._put_away()
            return
        used = {"head"}
        above = top[1] - px(GAP, k)              # the lowest point of what is over its head
        below = feet[1]                          # ... and the highest of what is under its feet
        if style == "ring":
            ring = view.ring(x, y, z, half)
            if ring is not None:
                used.add("ring")
                self._ring(ring, k, color, area)
                below = ring[1] + ring[3]
        elif style == "corners":
            wide = max(view.across(x, y, z + height / 2) * half, px(30, k))
            low, high = max(feet[1], top[1] + px(60, k)) + px(4, k), top[1] - px(4, k)
            box = (feet[0] + top[0]) / 2 - wide, high, (feet[0] + top[0]) / 2 + wide, low
            above, below = self._corners(box, k, color, area) - px(6, k), low
            used |= {f"corner{i}" for i in range(4)}
        head = self.bits["head"]
        w, h = head_size(style, info, self.font, k)
        head.draw((style, info, k, color), w, h, lambda c: draw_head(c, style, info, self.font, k, color))
        head.put(keep_in(top[0] - w / 2, w, area[2]), keep_in(above - h, h, area[3]), area)
        if rows:
            used.add("skills")
            self._skills(rows, feet[0], below, area)
        self._put_away(but=used)

    def _skills(self, rows, x, below, area):
        """The rows of skills, from UNDER pixels below `below`, in the middle at `x`."""
        s = self.settings()
        k, style = s.get("marker_skills_size", 100) / 100, s.get("colours_style", SR.STYLES[0])
        colors = {skill.kind: SR.colour_of(self.app, skill.kind) for row in rows for skill in row if skill.kind}
        w, h = skills_size(rows, k)
        bit = self._bit("skills")
        bit.draw((rows, k, style, tuple(sorted(colors.items()))), w, h, lambda c: draw_skills(
            c, rows, self.font, k, self.app.skill_icon, style, colors.get))
        bit.put(keep_in(x - w / 2, w, area[2]), keep_in(below + UNDER, h, area[3]), area)

    def _ring(self, ring, k, color, area):
        x, y, rx, ry = ring
        pad = px(8, k)
        rx, ry = max(px(14, k), 2 * round(rx / 2)), max(px(5, k), 2 * round(ry / 2))
        w, h = (STEP * math.ceil(2 * (r + pad) / STEP) for r in (rx, ry))
        bit = self._bit("ring")
        bit.draw((rx, ry, k, color), w, h, lambda c: draw_ring(c, w / 2, h / 2, rx, ry, k, color))
        bit.put(x - w / 2, y - h / 2, area)

    def _corners(self, box, k, color, area):
        """The four corners around `box`, kept inside the game window; the top of the box."""
        size, pad, arm = corner_size(k)
        x0, y0, x1, y1 = box
        x0, x1 = max(pad, x0), min(area[2] - pad, x1)
        y0, y1 = max(pad, y0), min(area[3] - pad, y1)
        for i, (sx, sy) in enumerate(CORNERS):
            bit = self._bit(f"corner{i}")
            at = (pad if sx > 0 else size - pad, pad if sy > 0 else size - pad)
            bit.draw((k, color), size, size, lambda c, a=at, s=(sx, sy): draw_corner(c, *a, *s, k, color))
            bit.put((x0 if sx > 0 else x1) - at[0], (y0 if sy > 0 else y1) - at[1], area)
        return y0

    # ------------------------------------------------------------ not like the others

    def redraw(self):
        for bit in self.bits.values():
            bit.drawn = None

    def mouse_style(self):
        pass                                     # (always clicked through, unlocked too)

    def _drag_start(self, e):
        pass

    def windows(self):
        return [bit.top for bit in self.bits.values() if bit.shown]

    def close(self):
        for name, bit in self.bits.items():
            if name != "head":
                bit.top.destroy()
        super().close()
