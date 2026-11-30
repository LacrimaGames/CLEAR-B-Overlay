"""The teleport hotbar: a row of place pictures over the game. A click on one warps there
(teleport.page.TeleportPage.go), with an Ariadne's Thread or the Ariadne skill.

Like the other overlays it lets the mouse through to the game, except on its buttons (the
places and the ⚙), and is dragged while the overlays are unlocked. The header names the place
under the pointer, and what the last warp did.
"""
import os
import time
import tkinter as tk

from ..overlays.floating import COLORS, GEAR, HEAD_H, Floating, tag_of
from . import places as P

PAD, GAP = 5, 4
SAY_FOR = 5.0             # seconds a warp's result stays in the header


def scaled(root, path, size):
    """The picture at `path` (ICON_SIZE square) as a Tk image `size` pixels square, averaged down."""
    image = tk.PhotoImage(master=root, file=path)
    n = image.width()
    if size >= n:
        return image
    rows = [row.split() for row in image.tk.splitlist(image.tk.call(image, "data"))]
    px = [[(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)) for c in row] for row in rows]
    lines = []
    for y in range(size):
        y0, y1 = y * n // size, max(y * n // size + 1, (y + 1) * n // size)
        line = []
        for x in range(size):
            x0, x1 = x * n // size, max(x * n // size + 1, (x + 1) * n // size)
            cells = [px[j][i] for j in range(y0, y1) for i in range(x0, x1)]
            line.append("#%02x%02x%02x" % tuple(sum(c[k] for c in cells) // len(cells) for k in range(3)))
        lines.append("{" + " ".join(line) + "}")
    small = tk.PhotoImage(master=root, width=size, height=size)
    small.put(" ".join(lines))
    return small


class Pictures:
    """The places' pictures, by size, made once."""

    def __init__(self, root):
        self.root, self.images, self.size = root, {}, None

    def get(self, place, size):
        if size != self.size:                 # a new size: the old pictures go
            self.images, self.size = {}, size
        path = P.icon_path(place)
        try:
            changed = os.path.getmtime(path) if path else None     # (a new own picture shows at once)
        except OSError:
            changed = None
        key = (tuple(place), size, path, changed)
        if key not in self.images:
            try:
                self.images[key] = scaled(self.root, path, size) if path else None
            except tk.TclError:
                self.images[key] = None
        return self.images[key]


class Hotbar(Floating):
    title = "CLEAR-B Overlay: teleport"
    position_key = "teleport_position"
    anchor = (0.5, 1.0)          # bottom centre
    default = (0, -360)
    kind = "teleport"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.said = None         # (text, until, failed): the last warp's result, in the header

    def places(self):
        return [p for p in (P.from_key(k) for k in self.settings()["teleport_places"]) if p]

    def enabled(self):
        return self.settings()["teleport_enabled"]

    def has_content(self):
        return bool(self.places())

    def _grid(self):
        s = self.settings()
        return s["teleport_icon"], max(1, s["teleport_per_row"])

    def size(self):
        icon, per = self._grid()
        n = max(len(self.places()), 1 if self.has_content() else 4)
        cols, lines = min(n, per), (n + per - 1) // per
        return max(cols * (icon + GAP) - GAP + 2 * PAD, 150), lines * (icon + GAP) - GAP + 2 * PAD

    def spot_of(self, i):
        icon, per = self._grid()
        return PAD + (i % per) * (icon + GAP), PAD + (i // per) * (icon + GAP)

    def paint(self, c, w, h):
        icon, _ = self._grid()
        pictures = self.app.teleports.pictures
        font = self.font(max(8, icon // 4), True)
        for i, place in enumerate(self.places()):
            x, y = self.spot_of(i)
            image = pictures.get(place, icon)
            if image is not None:
                c.create_image(x, y, image=image, anchor="nw")
            else:
                c.create_rectangle(x, y, x + icon, y + icon, fill=COLORS["bar_bg"], outline="")
                self.text(c, x + icon / 2, y + icon / 2, tag_of(place[1]), COLORS["text"], font)

    def paint_buttons(self, c, w):
        super().paint_buttons(c, w)              # the ⚙
        icon, _ = self._grid()
        going = self.app.teleports.going(self.overlay.client)
        for i, place in enumerate(self.places()):
            x, y = self.spot_of(i)
            y += HEAD_H
            name = f"place:{i}"
            self.zones[name] = (x, y, x + icon, y + icon)
            lit = self.hover == name or going == place
            c.create_rectangle(x - 1, y - 1, x + icon, y + icon, width=2 if lit else 1,
                               outline=COLORS["ok"] if lit else COLORS["border"])
        text, color = self.header_text()
        if text:
            c.create_rectangle(1, 1, w - GEAR - 6, HEAD_H - 1, fill=COLORS["bg"], outline="")
            c.create_text(6, HEAD_H // 2 + 1, text=self.fit(text, self.head_font(), w - GEAR - 14), anchor="w",
                          fill=color, font=self.head_font())

    def header_text(self):
        """What the header says instead of its name: the warp under way, its result for a few
        seconds, or the place under the pointer."""
        going = self.app.teleports.going(self.overlay.client)
        if going:
            return f"Warping to {P.label(going)}...", COLORS["ok"]
        if self.said and time.monotonic() < self.said[1]:
            return self.said[0], COLORS["glow"] if self.said[2] else COLORS["ok"]
        if self.hover and self.hover.startswith("place:"):
            places = self.places()
            i = int(self.hover.split(":")[1])
            if i < len(places):
                return P.label(places[i]), COLORS["text"]
        return "", None

    def say(self, text, failed=False):
        self.said = (text, time.monotonic() + SAY_FOR, failed)
        self.redraw()

    def pressed(self, name):
        if name.startswith("place:"):
            places = self.places()
            i = int(name.split(":")[1])
            if i < len(places):
                self.app.teleports.go(self.overlay.client, places[i])
            return
        super().pressed(name)
