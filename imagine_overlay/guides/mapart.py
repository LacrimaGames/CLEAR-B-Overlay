"""The dungeon maps as pictures: walls, floors and doors of an outline (steps.Outline), drawn in the
overlay's look, without any picture library (the app has none).

draw() makes a picture's bytes, which takes some 30 to 150 ms: Maps does that on a thread of its own, one
at a time, and keeps the last ones. View says where a point of the map lands on the picture.
"""
import logging
import math
import queue
import threading
import tkinter as tk
from itertools import accumulate

from . import steps as ST

log = logging.getLogger("guides")

GROUND, FLOOR, WALL, GLOW, GATE = (3, 24, 34), (19, 62, 76), (92, 196, 210), (70, 190, 205), (214, 158, 74)
GROUND_HEX = "#%02x%02x%02x" % GROUND
SUB = 3                       # lines of the floor's shape looked at per row of pixels
GLOWS, WALLS = 16, 32         # how many shades the glow and the wall itself have
LINE, SOFT, FAR = 0.55, 1.35, 4.0     # pixels from a wall's middle: all wall; none; no glow
KEPT = 16                     # pictures kept


class View:
    """The part of a map a picture `w` x `h` shows: `box` of the map, as large as it fits."""

    def __init__(self, box, w, h, pad=12, most=None):
        self.w, self.h = max(8, int(w)), max(8, int(h))
        x0, y0, x1, y1 = box
        self.k = min((self.w - 2 * pad) / max(1.0, x1 - x0), (self.h - 2 * pad) / max(1.0, y1 - y0))
        if most:
            self.k = min(self.k, most)
        self.ox = self.w / 2 - (x0 + x1) / 2 * self.k
        self.oy = self.h / 2 - (y0 + y1) / 2 * self.k

    def at(self, x, y):
        """Where (x, y) of the map is on the picture."""
        return x * self.k + self.ox, y * self.k + self.oy

    def shows(self, x, y, edge=0):
        a, b = self.at(x, y)
        return -edge <= a <= self.w + edge and -edge <= b <= self.h + edge

    def key(self):
        return self.w, self.h, round(self.k, 4), round(self.ox, 1), round(self.oy, 1)


def _mix(a, b, k):
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


def _palette():
    """The 256 colours a picture is made of, as three tables (red, green, blue). A pixel is
    floor shade (0 to 3) * 48 + wall shade (0 to 47), or 192 + floor shade * 16 + door shade."""
    colors = []
    for f in range(4):
        base = _mix(GROUND, FLOOR, f / 3)
        for s in range(GLOWS + WALLS):
            glow = _mix(base, GLOW, 0.34 * min(s, GLOWS) / GLOWS)
            colors.append(glow if s <= GLOWS else _mix(glow, WALL, (s - GLOWS) / (WALLS - 1)))
    for f in range(4):
        colors += [_mix(_mix(GROUND, FLOOR, f / 3), GATE, s / 15) for s in range(16)]
    return [bytes(c[i] for c in colors) for i in range(3)]


PALETTE = _palette()


def _shades(far, shade):
    """A table: shade by the squared distance in pixels (in eighths)."""
    return bytes(shade(math.sqrt(i / 8)) for i in range(int(far * far * 8) + 2))


def _wall_shade(d):
    if d >= FAR:
        return 0
    if d >= SOFT:
        return round(GLOWS * ((FAR - d) / (FAR - SOFT)) ** 1.6)
    return GLOWS + round((WALLS - 1) * min(1.0, (SOFT - d) / (SOFT - LINE)))


WALL_SHADES = _shades(FAR, _wall_shade)
THIN_SHADES = _shades(1.4, lambda d: round(15 * max(0.0, min(1.0, 1.4 - d))))


def _strokes(plane, w, h, segments, table, far):
    """Lines on `plane` (a byte a pixel): each pixel gets the table's shade for the nearest one."""
    most = len(table) - 1
    for ax, ay, bx, by in segments:
        if max(ax, bx) < -far or min(ax, bx) > w + far or max(ay, by) < -far or min(ay, by) > h + far:
            continue
        dx, dy = bx - ax, by - ay
        long = dx * dx + dy * dy or 1e-9
        steep = abs(dy) > abs(dx)
        if steep:                                 # row by row, else column by column
            lo, hi = (ay, by) if ay < by else (by, ay)
            slope, size, other = dx / dy, h, w
            reach = far * math.sqrt(1 + slope * slope)
        else:
            lo, hi = (ax, bx) if ax < bx else (bx, ax)
            slope, size, other = (dy / dx if dx else 0.0), w, h
            reach = far * math.sqrt(1 + slope * slope)
        for i in range(max(0, int(lo - far)), min(size, int(hi + far) + 2)):
            along = min(hi, max(lo, i))
            mid = ax + (along - ay) * slope if steep else ay + (along - ax) * slope
            for j in range(max(0, math.ceil(mid - reach)), min(other, int(mid + reach) + 1)):
                px, py = (j, i) if steep else (i, j)
                k = ((px - ax) * dx + (py - ay) * dy) / long
                k = 0.0 if k < 0 else 1.0 if k > 1 else k
                ex, ey = px - ax - k * dx, py - ay - k * dy
                d = int((ex * ex + ey * ey) * 8)
                if d < most:
                    shade, at = table[d], py * w + px
                    if shade > plane[at]:
                        plane[at] = shade


def _floor(w, h, segments):
    """The floor's shade (0 to 3) of every pixel: what an odd number of walls lies to the left of."""
    rows = [[] for _ in range(h * SUB)]
    for ax, ay, bx, by in segments:
        if ay == by:
            continue
        if ay > by:
            ax, ay, bx, by = bx, by, ax, ay
        slope = (bx - ax) / (by - ay)
        first, last = max(0, math.ceil(ay * SUB - 0.5)), min(h * SUB - 1, math.ceil(by * SUB - 0.5) - 1)
        for r in range(first, last + 1):
            rows[r].append(ax + ((r + 0.5) / SUB - ay) * slope)
    out = bytearray(w * h)
    for y in range(h):
        change = [0] * (w + 1)
        for r in range(y * SUB, y * SUB + SUB):
            xs = sorted(rows[r])
            for a, b in zip(xs[::2], xs[1::2]):
                i, j = max(0, min(w, math.ceil(a - 0.5))), max(0, min(w, math.ceil(b - 0.5)))
                if j > i:
                    change[i] += 1
                    change[j] -= 1
        if any(change):
            out[y * w:(y + 1) * w] = bytes(accumulate(change[:w]))
    return out


def _spill(floor, stop, w, h, x, y):
    """Fill the room (x, y) is in, up to what `stop` marks: for rooms whose walls aren't one closed line.
    Nothing, when it would run out of the picture."""
    start = y * w + x
    if stop[start] or floor[start]:
        return
    done, todo = {start}, [start]
    while todo:
        at = todo.pop()
        px = at % w
        if px == 0 or px == w - 1 or at < w or at >= w * (h - 1):
            return
        for near in (at - 1, at + 1, at - w, at + w):
            if near not in done and not stop[near] and not floor[near]:
                done.add(near)
                todo.append(near)
    for at in done:
        floor[at] = 3
    for at in done:                               # (the pixels under the wall's line too: no dark seam)
        for near in (at - 1, at + 1, at - w, at + w):
            floor[near] = 3


def draw(outline, view, places=()):
    """The picture of `outline` seen by `view`: PPM bytes. `places`: points that stand on a floor."""
    w, h = view.w, view.h
    lines, shape, gates, gate_shape = ([(*view.at(a, b), *view.at(c, d)) for a, b, c, d in part] for part in
                                       (outline.lines, outline.shape, outline.doors, outline.door_shape))
    walls = bytearray(w * h)
    _strokes(walls, w, h, lines, WALL_SHADES, FAR)
    floor = _floor(w, h, shape)
    doors = bytearray(5 * s for s in _floor(w, h, gate_shape))
    _strokes(doors, w, h, gates, THIN_SHADES, 1.4)
    stop = None
    for x, y in places:
        px, py = (round(v) for v in view.at(x, y))
        if 0 < px < w - 1 and 0 < py < h - 1 and not floor[py * w + px]:
            if stop is None:
                stop = bytes(a > GLOWS + 6 or b > 6 for a, b in zip(walls, doors))
            _spill(floor, stop, w, h, px, py)
    pixels = bytes(192 + f * 16 + d if d > 2 and wl < 200 else f * 48 + wl for f, wl, d in zip(floor, walls, doors))
    out = bytearray(3 * w * h)
    for i, table in enumerate(PALETTE):
        out[i::3] = pixels.translate(table)
    return b"P6\n%d %d\n255\n" % (w, h) + bytes(out)


class Maps:
    """The pictures of maps, made on a thread when first asked for."""

    def __init__(self, root):
        self.root = root
        self.images = {}              # {key: Tk image}, the last used last
        self.ready = {}               # {key: bytes}, made on the thread, not yet a Tk image
        self.asked = set()
        self.jobs = queue.SimpleQueue()
        self.thread = None

    def get(self, file, view, places=(), wait=False):
        """The Tk image of map `file` seen by `view`, or None while it is being drawn (`wait`: draw it
        now, for a preview)."""
        key = (file, view.key())
        image = self.images.pop(key, None)
        if image is None and wait and key not in self.ready:
            self._make(key, view, places)
        if image is None and key in self.ready:
            data = self.ready.pop(key)
            if data:
                try:
                    image = tk.PhotoImage(master=self.root, data=data, format="ppm")
                except tk.TclError as e:
                    log.warning("map %s not shown: %s", file, e)
        if image is not None:
            self.images[key] = image
            while len(self.images) > KEPT:
                old = next(iter(self.images))
                self.images.pop(old)
                self.asked -= {old}             # (drawn again when it is wanted again)
            return image
        if key not in self.asked:
            self.asked.add(key)
            self.jobs.put((key, view, tuple(places)))
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, daemon=True, name="dungeon maps")
                self.thread.start()
        return None

    def _work(self):
        while True:
            try:
                key, view, places = self.jobs.get(timeout=20)
            except queue.Empty:
                return
            self._make(key, view, places)

    def _make(self, key, view, places):
        try:
            outline = ST.outline(key[0])
            self.ready[key] = draw(outline, view, places) if outline else b""
        except Exception as e:
            log.warning("map %s not drawn: %s", key[0], e)
            self.ready[key] = b""


def maps(app):
    """The app's Maps (made when first needed)."""
    kept = app.__dict__.get("_dungeon_maps")
    if kept is None:
        kept = app.__dict__["_dungeon_maps"] = Maps(getattr(app, "root", None))
    return kept
